"""Guard local staff provisioning independently from any production database."""

import asyncio
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.config import BACKEND_DIRECTORY, Settings
from app.core.database import migration_heads
from app.models import Base


async def assert_owned_staff_database(settings: Settings, engine) -> None:
    if settings.database_url is None or settings.environment != "development":
        raise RuntimeError("Local staff provisioning requires the project development database.")
    url = make_url(settings.database_url.get_secret_value())
    if url.host != "127.0.0.1" or url.port != 15432 or url.database != "dwellground_dev":
        raise RuntimeError("Refusing staff provisioning outside the isolated development database.")
    async with engine.connect() as connection:
        if await connection.scalar(text("SELECT current_database()")) != "dwellground_dev":
            raise RuntimeError("Refusing staff provisioning on a mismatched live database.")
        actual = await connection.scalar(text("SHOW data_directory"))
        expected = BACKEND_DIRECTORY.parent / ".local/postgres/data"
        paths = await asyncio.gather(
            asyncio.to_thread(Path(actual).resolve), asyncio.to_thread(expected.resolve)
        )
        if paths[0] != paths[1]:
            raise RuntimeError("Refusing staff provisioning on a foreign PostgreSQL cluster.")
        tables = set(
            (
                await connection.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
                )
            ).scalars()
        )
        if (
            not tables <= {"alembic_version", *Base.metadata.tables}
            or "staff_invites" not in tables
        ):
            raise RuntimeError("Apply the explicit F05 migrations before provisioning local staff.")
        heads = set(
            (
                await connection.execute(text("SELECT version_num FROM public.alembic_version"))
            ).scalars()
        )
        if heads != migration_heads():
            raise RuntimeError(
                "The local development database is not at the current migration head."
            )
