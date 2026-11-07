"""F30 fourth delivery: least-privilege database roles (decision 160)."""

import base64
import hashlib
import hmac
import importlib.util
import secrets
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.database import migration_url
from app.models import Base

pytestmark = pytest.mark.integration
SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("database_roles", SCRIPTS / "database_roles.py")
roles = importlib.util.module_from_spec(spec)
spec.loader.exec_module(roles)

DATABASE = "dwellground_auth_test"
REFUSED = "42501"  # insufficient_privilege


@pytest.fixture
async def probe(auth_env, auth_database_url):
    """Throwaway application and read-only roles, removed again after each test."""
    suffix = uuid.uuid4().hex[:8]
    app, reader = f"dwellground_probe_{suffix}_app", f"dwellground_probe_{suffix}_ro"
    password = secrets.token_urlsafe(24)
    async with auth_env.engine.begin() as connection:
        await roles.ensure_role(connection, app, roles.scram_verifier(password))
        await roles.ensure_role(connection, reader, roles.scram_verifier(password))
        for statement in roles.grant_sql(DATABASE, roles.OWNER, app, reader):
            await connection.execute(text(statement))
    base = make_url(auth_database_url.get_secret_value())
    engines = {
        name: create_async_engine(
            base.set(username=name, password=password).render_as_string(hide_password=False),
            poolclass=NullPool,
        )
        for name in (app, reader)
    }
    try:
        yield SimpleNamespace(
            app=engines[app], reader=engines[reader], names=(app, reader), owner=auth_env.engine
        )
    finally:
        for engine in engines.values():
            await engine.dispose()
        async with auth_env.engine.begin() as connection:
            for name in (app, reader):
                await connection.execute(text(f'DROP OWNED BY "{name}"'))
                await connection.execute(text(f'DROP ROLE "{name}"'))


def sqlstate(error):
    original = error.orig
    return getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)


async def refused(engine, statement):
    # Autocommit, so statements that refuse to run inside a transaction (such as
    # CREATE DATABASE) reach the permission check instead.
    async with engine.connect() as connection:
        connection = await connection.execution_options(isolation_level="AUTOCOMMIT")
        with pytest.raises(DBAPIError) as caught:
            await connection.execute(text(statement))
    return sqlstate(caught.value)


async def test_application_role_has_row_rights_on_every_table_and_nothing_more(probe):
    app, reader = probe.names
    async with probe.owner.connect() as connection:
        attributes = (
            await connection.execute(
                text(
                    "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, "
                    "rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname = :name"
                ),
                {"name": app},
            )
        ).one()
        assert tuple(attributes) == (False, False, False, False, False, True)
        for table in Base.metadata.tables:
            rights = await connection.scalar(
                text(
                    "SELECT has_table_privilege(:role, :table, 'SELECT') "
                    "AND has_table_privilege(:role, :table, 'INSERT') "
                    "AND has_table_privilege(:role, :table, 'UPDATE') "
                    "AND has_table_privilege(:role, :table, 'DELETE') "
                    "AND NOT has_table_privilege(:role, :table, 'TRUNCATE') "
                    "AND NOT has_table_privilege(:role, :table, 'REFERENCES') "
                    "AND NOT has_table_privilege(:role, :table, 'TRIGGER') "
                    "AND has_table_privilege(:reader, :table, 'SELECT') "
                    "AND NOT has_table_privilege(:reader, :table, 'INSERT') "
                    "AND NOT has_table_privilege(:reader, :table, 'UPDATE') "
                    "AND NOT has_table_privilege(:reader, :table, 'DELETE')"
                ),
                {"role": app, "reader": reader, "table": f"public.{table}"},
            )
            assert rights, table
    async with probe.app.connect() as connection:
        assert await connection.scalar(text("SELECT current_user")) == app
        assert await connection.scalar(text("SELECT count(*) FROM alembic_version")) == 1
        # Row locks used by the application's own transactions still work.
        await connection.execute(text("SELECT id FROM users FOR UPDATE"))
        await connection.execute(text("SELECT pg_advisory_xact_lock(42)"))
        await connection.rollback()


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE public.probe_created (id integer)",
        "ALTER TABLE users ADD COLUMN probe integer",
        "DROP TABLE users",
        "TRUNCATE users",
        "CREATE INDEX probe_index ON users (id)",
        "CREATE SCHEMA probe_schema",
        "CREATE ROLE probe_role",
        "CREATE DATABASE probe_database",
        "UPDATE alembic_version SET version_num = version_num",
        "DELETE FROM alembic_version",
        "SELECT rolpassword FROM pg_authid",
        "SHOW data_directory",
    ],
)
async def test_application_role_cannot_change_the_schema_or_see_secrets(probe, statement):
    assert await refused(probe.app, statement) == REFUSED


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO alembic_version VALUES ('probe')",
        "UPDATE users SET email = email",
        "DELETE FROM users",
        "CREATE TABLE public.probe_created (id integer)",
        "TRUNCATE users",
    ],
)
async def test_read_only_role_only_reads(probe, statement):
    async with probe.reader.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM alembic_version")) == 1
    assert await refused(probe.reader, statement) == REFUSED


async def test_tables_from_later_migrations_get_the_same_rights(probe):
    table = f"probe_later_{uuid.uuid4().hex[:8]}"
    async with probe.owner.begin() as connection:
        await connection.execute(text(f"CREATE TABLE public.{table} (id integer)"))
    try:
        async with probe.app.begin() as connection:
            await connection.execute(text(f"INSERT INTO public.{table} VALUES (1)"))
            await connection.execute(text(f"UPDATE public.{table} SET id = 2"))
        async with probe.reader.connect() as connection:
            assert await connection.scalar(text(f"SELECT id FROM public.{table}")) == 2
        assert await refused(probe.reader, f"DELETE FROM public.{table}") == REFUSED
        assert await refused(probe.app, f"DROP TABLE public.{table}") == REFUSED
    finally:
        async with probe.owner.begin() as connection:
            await connection.execute(text(f"DROP TABLE public.{table}"))


async def test_unexpected_group_membership_is_refused_and_attributes_reset(probe):
    app, _ = probe.names
    async with probe.owner.begin() as connection:
        await connection.execute(text(f'ALTER ROLE "{app}" CREATEDB'))
        await roles.ensure_role(connection, app)
        assert not await connection.scalar(
            text("SELECT rolcreatedb FROM pg_roles WHERE rolname = :name"), {"name": app}
        )
        await connection.execute(text(f'GRANT pg_read_all_data TO "{app}"'))
    async with probe.owner.connect() as connection:
        with pytest.raises(RuntimeError, match="unexpected groups"):
            await roles.ensure_role(connection, app)
        await connection.rollback()
    async with probe.owner.begin() as connection:
        await connection.execute(text(f'REVOKE pg_read_all_data FROM "{app}"'))


def test_scram_verifier_matches_postgresql_format():
    salt = bytes(range(16))
    verifier = roles.scram_verifier("pencil", salt=salt)
    method, rest = verifier.split("$", 1)
    iterations_salt, keys = rest.split("$")
    iterations, encoded_salt = iterations_salt.split(":")
    stored, server = (base64.b64decode(part) for part in keys.split(":"))
    assert method == "SCRAM-SHA-256" and iterations == "4096"
    assert base64.b64decode(encoded_salt) == salt
    salted = hashlib.pbkdf2_hmac("sha256", b"pencil", salt, 4096)
    client = hmac.new(salted, b"Client Key", "sha256").digest()
    assert stored == hashlib.sha256(client).digest()
    assert server == hmac.new(salted, b"Server Key", "sha256").digest()
    assert "pencil" not in verifier and roles.scram_verifier("pencil") != verifier


def test_grant_statements_reject_unsafe_names_and_never_include_passwords():
    statements = roles.grant_sql("dwellground", "dwellground", "dwellground_app", "dwellground_ro")
    assert all("PASSWORD" not in statement for statement in statements)
    assert any("ALTER DEFAULT PRIVILEGES" in statement for statement in statements)
    for unsafe in ('app"; DROP TABLE users; --', "App", "1app", ""):
        with pytest.raises(ValueError):
            roles.grant_sql("dwellground", "dwellground", unsafe)


def test_migrations_use_the_owner_only_for_the_same_database():
    service = "postgresql+asyncpg://dwellground_app:a@127.0.0.1:15432/dwellground_dev"
    owner = "postgresql+asyncpg://dwellground:b@127.0.0.1:15432/dwellground_dev"
    other = "postgresql+asyncpg://dwellground:b@127.0.0.1:15432/dwellground_auth_test"

    def settings(**values):
        return Settings.model_construct(
            **{key: SecretStr(value) if value else None for key, value in values.items()}
        )

    assert migration_url(settings(database_url=service, migration_database_url=None)) == service
    assert migration_url(settings(database_url=service, migration_database_url=owner)) == owner
    with pytest.raises(RuntimeError, match="different database"):
        migration_url(settings(database_url=service, migration_database_url=other))
    with pytest.raises(RuntimeError, match="Configure"):
        migration_url(settings(database_url=None, migration_database_url=owner))
