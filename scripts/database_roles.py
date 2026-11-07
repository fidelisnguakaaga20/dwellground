"""Separate database roles: migration owner, application and read-only (F30, decision 160).

The schema owner runs migrations only. The application role reads and writes rows but
cannot create, alter, drop or truncate tables, create roles or databases, or change the
recorded migration version. The read-only role only reads rows, for reports.

  apply  Create or update the guarded auth test database's application role, store its
         URL in ignored backend/.env, and check it. The browser journeys run the API and
         worker as this role, so every journey proves the application works without
         owner rights.
  sql    Print the grant statements for a database (no passwords), for the production
         runbook.

Passwords are sent to PostgreSQL only as SCRAM-SHA-256 verifiers, never as plain text.
Never prints passwords or database URLs.
"""

import argparse
import asyncio
import base64
import hashlib
import hmac
import os
import re
import secrets
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))
sys.path.insert(0, str(WORKSPACE / "scripts"))

from app.core.config import Settings
from dev_database import ENV_FILE, atomic_write_env
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

OWNER = "dwellground"
TEST_APP = "dwellground_test_app"
TEST_DATABASE = "dwellground_auth_test"
TEST_APP_VARIABLE = "DWELLGROUND_AUTH_TEST_APP_DATABASE_URL"
NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}")
ATTRIBUTES = (
    "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT"
)
# Only the test application role may read server settings: the synthetic test modes
# confirm they run on this project's own cluster by reading its data directory.
TEST_ONLY_MEMBERSHIP = "pg_read_all_settings"


def identifier(name):
    if not NAME.fullmatch(name):
        raise ValueError("Use a lowercase role or database name.")
    return f'"{name}"'


def scram_verifier(password, salt=None, iterations=4096):
    """PostgreSQL's SCRAM-SHA-256 stored form, so the server never sees the password."""
    salt = salt or os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    client = hmac.new(salted, b"Client Key", "sha256").digest()
    stored = hashlib.sha256(client).digest()
    server = hmac.new(salted, b"Server Key", "sha256").digest()
    encode = lambda value: base64.b64encode(value).decode("ascii")
    return (
        f"SCRAM-SHA-256${iterations}:{encode(salt)}${encode(stored)}:{encode(server)}"
    )


def grant_sql(database, owner, app, readonly=None):
    """Statements that give the application and read-only roles exactly their rights."""
    db, own, app_role = identifier(database), identifier(owner), identifier(app)
    readers = [app_role] + ([identifier(readonly)] if readonly else [])
    statements = [
        f"REVOKE ALL ON DATABASE {db} FROM PUBLIC",
        f"GRANT CONNECT ON DATABASE {db} TO {', '.join(readers)}",
        "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
        f"GRANT USAGE ON SCHEMA public TO {', '.join(readers)}",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {app_role}",
        f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {app_role}",
        # Only migrations move the recorded schema version.
        f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.alembic_version FROM {app_role}",
        # Tables created by later migrations get the same rights automatically.
        (
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {own} IN SCHEMA public "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {app_role}"
        ),
        (
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {own} IN SCHEMA public "
            f"GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {app_role}"
        ),
    ]
    if readonly:
        reader = identifier(readonly)
        statements += [
            f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {reader}",
            (
                f"ALTER DEFAULT PRIVILEGES FOR ROLE {own} IN SCHEMA public "
                f"GRANT SELECT ON TABLES TO {reader}"
            ),
        ]
    return statements


async def ensure_role(connection, name, verifier=None, memberships=()):
    """Create the role, or reset its attributes; set a password only when given one.

    Refuses a role that belongs to any group other than the expected ones, so an
    earlier manual grant can never leave the application with extra rights.
    """
    role = identifier(name)
    exists = await connection.scalar(
        text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": name}
    )
    password = f" PASSWORD '{verifier}'" if verifier else ""
    if verifier and not re.fullmatch(
        r"SCRAM-SHA-256\$\d+:[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+", verifier
    ):
        raise ValueError("Unexpected password verifier.")
    verb = "ALTER" if exists else "CREATE"
    # Raw SQL: the verifier contains ":" and "$", which text() would read as parameters.
    await connection.exec_driver_sql(f"{verb} ROLE {role} WITH {ATTRIBUTES}{password}")
    groups = set(
        (
            await connection.execute(
                text(
                    "SELECT g.rolname FROM pg_auth_members m "
                    "JOIN pg_roles g ON g.oid = m.roleid "
                    "JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = :name"
                ),
                {"name": name},
            )
        ).scalars()
    )
    if not groups <= set(memberships):
        raise RuntimeError(
            "The role belongs to unexpected groups; inspect it manually."
        )
    for group in memberships:
        await connection.execute(text(f"GRANT {identifier(group)} TO {role}"))


def stored_values():
    values = {}
    existing = ENV_FILE.read_text(encoding="utf-8-sig") if ENV_FILE.exists() else ""
    for line in existing.splitlines():
        if line and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return existing, values


async def apply():
    settings = Settings()
    owner_secret = settings.auth_test_database_url
    if owner_secret is None:
        raise RuntimeError(
            "Start the local database helper to configure the auth test database."
        )
    owner_url = make_url(owner_secret.get_secret_value())
    if (owner_url.host, owner_url.port, owner_url.database, owner_url.username) != (
        "127.0.0.1",
        15432,
        TEST_DATABASE,
        OWNER,
    ):
        raise RuntimeError(
            "Roles are applied only to this project's own auth test database."
        )
    from tests.auth.support import assert_owned_auth_database

    existing, values = stored_values()
    stored = values.get(TEST_APP_VARIABLE)
    password = None
    if stored:
        try:
            url = make_url(stored)
        except Exception:  # noqa: BLE001 - the parse error would quote the password
            raise RuntimeError(
                "The stored application role setting is unexpected; nothing changed."
            ) from None
        if (url.host, url.port, url.database, url.username) != (
            "127.0.0.1",
            15432,
            TEST_DATABASE,
            TEST_APP,
        ) or not url.password:
            raise RuntimeError(
                "The stored application role setting is unexpected; nothing changed."
            )
    else:
        password = secrets.token_urlsafe(32)
    engine = create_async_engine(owner_secret.get_secret_value(), poolclass=NullPool)
    try:
        await assert_owned_auth_database(engine, owner_secret)
        async with engine.begin() as connection:
            await ensure_role(
                connection,
                TEST_APP,
                scram_verifier(password) if password else None,
                memberships=(TEST_ONLY_MEMBERSHIP,),
            )
            for statement in grant_sql(TEST_DATABASE, OWNER, TEST_APP):
                await connection.execute(text(statement))
    finally:
        await engine.dispose()
    if password:
        app_url = owner_url.set(username=TEST_APP, password=password)
        line = f"{TEST_APP_VARIABLE}={app_url.render_as_string(hide_password=False)}"
        prefix = existing + ("\n" if existing and not existing.endswith("\n") else "")
        atomic_write_env(ENV_FILE, prefix + line + "\n")
        stored = app_url.render_as_string(hide_password=False)
    await check_application_role(SecretStr(stored))
    return SecretStr(stored)


async def check_application_role(secret):
    """Confirm the role can read the schema version but cannot change the schema."""
    engine = create_async_engine(secret.get_secret_value(), poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            if await connection.scalar(text("SELECT current_user")) != TEST_APP:
                raise RuntimeError(
                    "The application role check connected as another role."
                )
            await connection.scalar(text("SELECT count(*) FROM alembic_version"))
            allowed = await connection.scalar(
                text(
                    "SELECT has_schema_privilege(current_user, 'public', 'CREATE') "
                    "OR has_table_privilege(current_user, 'public.alembic_version', 'UPDATE')"
                )
            )
            if allowed:
                raise RuntimeError("The application role can still change the schema.")
    finally:
        await engine.dispose()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "apply", help="Prepare the auth test database's application role"
    )
    show = commands.add_parser("sql", help="Print grant statements for review")
    show.add_argument("--database", required=True)
    show.add_argument("--owner", default=OWNER)
    show.add_argument("--app", default="dwellground_app")
    show.add_argument("--readonly", default="dwellground_readonly")
    arguments = parser.parse_args(argv)
    if arguments.command == "sql":
        for statement in grant_sql(
            arguments.database, arguments.owner, arguments.app, arguments.readonly
        ):
            print(statement + ";")
        return 0
    asyncio.run(apply())
    print(
        f"Application role {TEST_APP} is ready on the auth test database: it can read and "
        "write rows but cannot change the schema. Its URL is in ignored backend/.env."
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Database roles were not applied: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    except Exception as error:  # noqa: BLE001 - never print a driver trace with credentials
        print(
            f"Database roles were not applied ({type(error).__name__}).",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
