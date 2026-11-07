"""F30: sign everyone out at once for breach containment (decision 162)."""

import importlib.util
from argparse import Namespace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, update

from app.models.auth import AuthAuditLog, AuthSession
from app.services.session_revocation import active_sessions, end_sessions
from tests.auth.support import login, register
from tests.auth.test_lifecycle import administrator
from tests.auth.test_retention import factory

pytestmark = pytest.mark.integration


async def counts(auth_env, scope):
    async with factory(auth_env)() as database:
        return await active_sessions(database, scope)


async def apply(auth_env, scope, now=None):
    async with factory(auth_env)() as database, database.begin():
        return await end_sessions(database, scope, now)


async def signed_in(client):
    return (await client.get("/api/v1/auth/me")).status_code == 200


async def test_staff_then_everyone_are_signed_out_and_audited(auth_env):
    async with auth_env.client() as resident, auth_env.client() as staff:
        credentials = await register(resident)
        assert (await login(resident, credentials)).status_code == 200
        await administrator(auth_env, staff, "containment-admin@example.com")
        assert await signed_in(resident) and await signed_in(staff)
        async with auth_env.engine.connect() as connection:
            anonymous_before = await connection.scalar(
                select(func.count()).where(
                    AuthSession.user_id.is_(None), AuthSession.revoked_at.is_(None)
                )
            )
        everyone = await counts(auth_env, "all")
        staff_only = await counts(auth_env, "staff")
        assert everyone["people"] == 2 and staff_only["people"] == 1
        # Counting changes nothing.
        assert await counts(auth_env, "all") == everyone
        assert await signed_in(resident) and await signed_in(staff)

        assert await apply(auth_env, "staff") == staff_only
        assert await signed_in(resident) and not await signed_in(staff)
        assert await counts(auth_env, "staff") == {"sessions": 0, "people": 0}

        result = await apply(auth_env, "all")
        assert result["people"] == 1 and result["sessions"] >= 1
        assert not await signed_in(resident)
        assert await counts(auth_env, "all") == {"sessions": 0, "people": 0}
        # Running it again is harmless and finds nothing.
        assert await apply(auth_env, "all") == {"sessions": 0, "people": 0}

        async with auth_env.engine.connect() as connection:
            audited = await connection.scalar(
                select(func.count()).where(AuthAuditLog.action == "logout_all")
            )
            assert audited == 2
            # Anonymous visitor sessions (CSRF only) are left alone.
            assert (
                await connection.scalar(
                    select(func.count()).where(
                        AuthSession.user_id.is_(None), AuthSession.revoked_at.is_(None)
                    )
                )
                >= anonymous_before
            )
        # People simply sign in again.
        assert (await login(resident, credentials)).status_code == 200
        assert await signed_in(resident)


async def test_expired_sessions_are_neither_counted_nor_changed(auth_env):
    async with auth_env.client() as resident:
        assert (await login(resident, await register(resident))).status_code == 200
        past = datetime.now(UTC) - timedelta(minutes=1)
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(AuthSession)
                .where(AuthSession.user_id.is_not(None))
                .values(created_at=past - timedelta(days=1), expires_at=past)
            )
        assert await counts(auth_env, "all") == {"sessions": 0, "people": 0}
        assert await apply(auth_env, "all") == {"sessions": 0, "people": 0}
        async with auth_env.engine.connect() as connection:
            assert (
                await connection.scalar(
                    select(func.count()).where(
                        AuthSession.user_id.is_not(None), AuthSession.revoked_at.is_not(None)
                    )
                )
                == 0
            )


async def test_unknown_scope_is_refused(auth_env):
    async with factory(auth_env)() as database:
        with pytest.raises(ValueError, match="scope"):
            await active_sessions(database, "everyone")
        with pytest.raises(ValueError, match="scope"):
            await end_sessions(database, "tenants")


def end_sessions_script():
    path = Path(__file__).resolve().parents[3] / "scripts/end_sessions.py"
    spec = importlib.util.spec_from_file_location("end_sessions_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_command_counts_then_ends_sessions_on_the_guarded_test_database(
    auth_env, monkeypatch
):
    script = end_sessions_script()
    monkeypatch.setenv("DWELLGROUND_ENVIRONMENT", "test")
    monkeypatch.setenv("DWELLGROUND_DATABASE_URL", auth_env.database_url.get_secret_value())
    async with auth_env.client() as resident:
        assert (await login(resident, await register(resident))).status_code == 200
        dry = await script.run(Namespace(scope="all", apply=False, test_database=True))
        assert dry == {"ended": False, "sessions": 1, "people": 1}
        assert await signed_in(resident)
        done = await script.run(Namespace(scope="all", apply=True, test_database=True))
        assert done == {"ended": True, "sessions": 1, "people": 1}
        assert not await signed_in(resident)


async def test_command_refuses_any_database_but_the_project_development_one(auth_env, monkeypatch):
    script = end_sessions_script()
    monkeypatch.setenv("DWELLGROUND_ENVIRONMENT", "development")
    monkeypatch.setenv("DWELLGROUND_DATABASE_URL", auth_env.database_url.get_secret_value())
    async with auth_env.client() as resident:
        assert (await login(resident, await register(resident))).status_code == 200
        with pytest.raises(RuntimeError, match="Refusing"):
            await script.run(Namespace(scope="all", apply=True, test_database=False))
        assert await signed_in(resident)
