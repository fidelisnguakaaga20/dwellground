"""PostgreSQL connection lifecycle and non-mutating readiness probes."""

import asyncio
import logging
from pathlib import Path

from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import Settings
from app.schemas.health import ReadinessChecks

logger = logging.getLogger("dwellground.database")


def migration_url(settings: Settings) -> str:
    """The URL migrations use: the schema owner when configured, else the service URL.

    The owner URL must name the same server and database as the service URL, so a
    stray setting can never point migrations at a different database.
    """
    if settings.database_url is None:
        raise RuntimeError("Configure DWELLGROUND_DATABASE_URL before running migrations.")
    service = settings.database_url.get_secret_value()
    if settings.migration_database_url is None:
        return service
    owner = settings.migration_database_url.get_secret_value()
    left, right = make_url(service), make_url(owner)
    if (left.host, left.port, left.database) != (right.host, right.port, right.database):
        raise RuntimeError("The migration database setting names a different database.")
    return owner


def migration_heads() -> set[str]:
    directory = Path(__file__).resolve().parents[2] / "migrations"
    return set(ScriptDirectory(str(directory)).get_heads())


def create_database_engine(settings: Settings) -> AsyncEngine | None:
    if settings.database_url is None:
        return None
    return create_async_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args={"timeout": settings.database_timeout_seconds},
    )


async def probe_database(
    engine: AsyncEngine | None, expected_heads: set[str], timeout_seconds: float
) -> ReadinessChecks:
    if engine is None:
        return ReadinessChecks(database="not_configured", migrations="unknown")
    try:
        async with asyncio.timeout(timeout_seconds):
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
                version_table = await connection.scalar(
                    text("SELECT to_regclass('public.alembic_version')")
                )
                if version_table is None:
                    return ReadinessChecks(database="ok", migrations="pending")
                result = await connection.execute(
                    text("SELECT version_num FROM public.alembic_version")
                )
                actual_heads = set(result.scalars().all())
                return ReadinessChecks(
                    database="ok",
                    migrations="current" if actual_heads == expected_heads else "pending",
                )
    except Exception as error:
        # Exception strings can contain credentials or database/server details.
        logger.warning("database_probe_failed", extra={"error_type": type(error).__name__})
        return ReadinessChecks(database="unavailable", migrations="unknown")
