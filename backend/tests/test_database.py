import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import probe_database


def fake_engine(version_table, revisions):
    scalar_result = SimpleNamespace(all=lambda: revisions)
    result = SimpleNamespace(scalars=lambda: scalar_result)
    connection = SimpleNamespace(
        execute=AsyncMock(return_value=result), scalar=AsyncMock(return_value=version_table)
    )

    @asynccontextmanager
    async def connect():
        yield connection

    return cast(AsyncEngine, SimpleNamespace(connect=connect)), connection


@pytest.mark.parametrize(
    ("version_table", "revisions", "expected"),
    [
        (None, [], "pending"),
        ("alembic_version", [], "pending"),
        ("alembic_version", ["older_revision"], "pending"),
        ("alembic_version", ["0001_foundation"], "current"),
        ("alembic_version", ["0001_foundation", "unexpected_head"], "pending"),
    ],
)
async def test_database_probe_requires_exact_migration_heads(
    version_table, revisions, expected
) -> None:
    engine, _ = fake_engine(version_table, revisions)
    result = await probe_database(engine, {"0001_foundation"}, 1)
    assert result.database == "ok"
    assert result.migrations == expected


async def test_probe_failure_never_logs_raw_exception_or_credentials(monkeypatch) -> None:
    engine, connection = fake_engine(None, [])
    connection.execute.side_effect = RuntimeError("synthetic-password server-details")
    warning = Mock()
    monkeypatch.setattr("app.core.database.logger.warning", warning)
    result = await probe_database(engine, {"0001_foundation"}, 1)
    assert result.database == "unavailable"
    assert "synthetic-password" not in str(warning.call_args)
    assert "server-details" not in str(warning.call_args)
    warning.assert_called_once_with("database_probe_failed", extra={"error_type": "RuntimeError"})


async def test_probe_deadline_is_enforced(monkeypatch) -> None:
    engine, connection = fake_engine(None, [])

    async def slow_query(*args):
        await asyncio.sleep(10)

    connection.execute.side_effect = slow_query
    monkeypatch.setattr("app.core.database.logger.warning", Mock())
    result = await probe_database(engine, {"0001_foundation"}, 0.01)
    assert result.database == "unavailable"
