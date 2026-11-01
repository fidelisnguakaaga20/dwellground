import asyncio
import os
import sys
from pathlib import Path

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import BACKEND_DIRECTORY, Settings
from app.main import create_app
from app.models import Base


@pytest.mark.integration
async def test_real_postgresql_migration_round_trip_and_readiness() -> None:
    configured = Settings()
    if configured.test_database_url is None:
        pytest.skip("Start scripts/dev_database.py to configure the isolated PostgreSQL test DB.")
    database_url = configured.test_database_url.get_secret_value()
    url = make_url(database_url)
    assert url.host == "127.0.0.1" and url.port == 15432
    assert url.database == "dwellground_test", "Refusing migration tests on another database."

    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            data_directory = await connection.scalar(text("SHOW data_directory"))
            owned_directory = BACKEND_DIRECTORY.parent / ".local" / "postgres" / "data"
            actual_directory, expected_directory = await asyncio.gather(
                asyncio.to_thread(Path(data_directory).resolve),
                asyncio.to_thread(owned_directory.resolve),
            )
            assert actual_directory == expected_directory, (
                "Refusing migration tests on a cluster outside this workspace."
            )
            result = await connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
            actual_tables = set(result.scalars().all())
            assert actual_tables <= {"alembic_version", *Base.metadata.tables}, (
                "Refusing migration tests when unrelated tables exist."
            )
            for name in actual_tables - {"alembic_version"}:
                count = await connection.scalar(
                    select(func.count()).select_from(Base.metadata.tables[name])
                )
                assert count == 0, "Refusing the foundation round trip on a populated database."
    finally:
        await engine.dispose()

    environment = os.environ.copy()
    environment["DWELLGROUND_DATABASE_URL"] = database_url

    async def migrate(direction: str, target: str) -> None:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(BACKEND_DIRECTORY / "alembic.ini"),
            direction,
            target,
            cwd=BACKEND_DIRECTORY,
            env=environment,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await process.communicate()
        sanitized = output.decode(errors="replace").replace(database_url, "[redacted]")
        if url.password:
            sanitized = sanitized.replace(url.password, "[redacted]")
        assert process.returncode == 0, sanitized

    settings = Settings(_env_file=None, database_url=database_url, environment="test")
    application = create_app(settings)
    await migrate("downgrade", "base")
    async with LifespanManager(application):
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client:
            before = await client.get("/api/v1/health/ready")
            assert before.status_code == 503
            assert before.json()["checks"] == {"database": "ok", "migrations": "pending"}

            await migrate("upgrade", "head")
            ready = await client.get("/api/v1/health/ready")
            assert ready.status_code == 200
            assert ready.json()["checks"] == {"database": "ok", "migrations": "current"}

            await migrate("downgrade", "base")
            assert (await client.get("/api/v1/health/ready")).status_code == 503
            await migrate("upgrade", "head")
            assert (await client.get("/api/v1/health/ready")).status_code == 200
