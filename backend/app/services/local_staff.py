"""Guard local staff provisioning independently from any production database."""

import asyncio
from pathlib import Path

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.config import BACKEND_DIRECTORY, LIVE_TEST_DATABASE, SCHEMA_OWNER, Settings
from app.core.database import migration_heads
from app.models import Base


async def assert_owned_staff_database(settings: Settings, engine) -> None:
    if settings.database_url is None or settings.environment != "development":
        raise RuntimeError("Local staff provisioning requires the project development database.")
    await assert_project_database(settings.database_url, engine, "dwellground_dev")


async def assert_owned_live_test_database(owner_url: SecretStr, engine) -> None:
    """The separate live-test database on this project's own cluster (decision 166)."""
    await assert_project_database(owner_url, engine, LIVE_TEST_DATABASE)


async def assert_owned_service_database(settings: Settings, engine) -> None:
    """Workers: the development database, or the live-test one as its own role."""
    if settings.environment == "live_test":
        await assert_live_test_service_database(settings, engine)
    else:
        await assert_owned_staff_database(settings, engine)


async def assert_live_test_service_database(settings: Settings, engine) -> None:
    """Live-test workers connect as the application role, which cannot read the cluster's
    data directory; `live_test.py setup` checked the cluster as the owner (decision 168)."""
    url = make_url(settings.database_url.get_secret_value()) if settings.database_url else None
    if (
        settings.environment != "live_test"
        or url is None
        or (url.host, url.port, url.database) != ("127.0.0.1", 15432, LIVE_TEST_DATABASE)
        or url.username == SCHEMA_OWNER
    ):
        raise RuntimeError(
            "Refusing: live-test workers run only on the live-test database as its "
            "application role."
        )
    async with engine.connect() as connection:
        if await connection.scalar(text("SELECT current_database()")) != LIVE_TEST_DATABASE:
            raise RuntimeError("Refusing: connected to a different database.")
        if await connection.scalar(text("SELECT current_user")) != url.username:
            raise RuntimeError("Refusing: connected as a different role.")
        await assert_current_schema(connection)


async def assert_project_database(secret: SecretStr, engine, name: str) -> None:
    url = make_url(secret.get_secret_value())
    if url.host != "127.0.0.1" or url.port != 15432 or url.database != name:
        raise RuntimeError(f"Refusing: this runs only on the project's own {name} database.")
    async with engine.connect() as connection:
        if await connection.scalar(text("SELECT current_database()")) != name:
            raise RuntimeError("Refusing staff provisioning on a mismatched live database.")
        actual = await connection.scalar(text("SHOW data_directory"))
        expected = BACKEND_DIRECTORY.parent / ".local/postgres/data"
        paths = await asyncio.gather(
            asyncio.to_thread(Path(actual).resolve), asyncio.to_thread(expected.resolve)
        )
        if paths[0] != paths[1]:
            raise RuntimeError("Refusing staff provisioning on a foreign PostgreSQL cluster.")
        await assert_current_schema(connection)


async def assert_current_schema(connection) -> None:
    tables = set(
        (
            await connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            )
        ).scalars()
    )
    if not tables <= {"alembic_version", *Base.metadata.tables} or "staff_invites" not in tables:
        raise RuntimeError("Apply the explicit F05 migrations before provisioning local staff.")
    heads = set(
        (await connection.execute(text("SELECT version_num FROM public.alembic_version"))).scalars()
    )
    if heads != migration_heads():
        raise RuntimeError("The local development database is not at the current migration head.")
