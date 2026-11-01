from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.core.auth_security import secret_hash
from app.models.auth import AuthSession, User, UserRole
from tests.auth.support import PASSWORD, csrf, login, post, register

pytestmark = pytest.mark.integration


async def test_login_rotates_anonymous_secret_and_logout_revokes_replay(auth_env):
    async with auth_env.client() as client:
        payload = await register(client)
        before = client.cookies.get("dwellground_session")
        result = await login(client, payload)
        assert result.status_code == 200
        after = client.cookies.get("dwellground_session")
        assert bool(before != after)
        async with auth_env.engine.connect() as connection:
            old = (
                await connection.execute(
                    select(AuthSession.__table__).where(
                        AuthSession.token_hash == secret_hash(before)
                    )
                )
            ).one()
            current = (
                await connection.execute(
                    select(AuthSession.__table__).where(
                        AuthSession.token_hash == secret_hash(after)
                    )
                )
            ).one()
            assert old.revoked_at is not None and current.revoked_at is None
            assert bool(current.token_hash != after)
        assert (await client.get("/api/v1/auth/me")).status_code == 200
        assert (
            await client.get("/api/v1/auth/me", headers={"Cookie": f"dwellground_session={before}"})
        ).status_code == 401
        assert (await post(client, "logout", {})).status_code == 200
        assert (
            await client.get("/api/v1/auth/me", headers={"Cookie": f"dwellground_session={after}"})
        ).status_code == 401


async def test_unknown_email_and_wrong_password_are_indistinguishable(auth_env):
    async with auth_env.client() as client:
        payload = await register(client)
        wrong = await login(client, {**payload, "password": "Wrong synthetic passphrase"})
        missing = await login(client, {"email": "missing@example.com", "password": PASSWORD})
        assert wrong.status_code == missing.status_code == 401
        assert wrong.json() == missing.json() == {"detail": "Email or password is incorrect."}


@pytest.mark.parametrize("remember,absolute,idle", [(False, 86400, 43200), (True, 2592000, 604800)])
async def test_cookie_flags_and_server_lifetimes(auth_env, remember, absolute, idle):
    async with auth_env.client() as client:
        payload = await register(client)
        result = await login(client, payload, remember)
        attributes = result.headers["set-cookie"].lower()
        assert bool(
            "httponly" in attributes and "samesite=lax" in attributes and "path=/" in attributes
        )
        assert bool("domain=" not in attributes)
        assert bool(("max-age=2592000" in attributes) == remember)
        async with auth_env.engine.connect() as connection:
            row = (
                await connection.execute(
                    select(AuthSession.__table__).where(AuthSession.user_id.is_not(None))
                )
            ).one()
            assert (row.expires_at - row.created_at).total_seconds() == absolute
            assert row.idle_timeout_seconds == idle
            assert row.remembered == remember


@pytest.mark.parametrize("expiry", ["idle", "absolute"])
async def test_expired_sessions_cannot_be_refreshed_by_me(auth_env, expiry):
    async with auth_env.client() as client:
        payload = await register(client)
        assert (await login(client, payload)).status_code == 200
        now = datetime.now(UTC)
        values = (
            {"last_seen_at": now - timedelta(hours=13)}
            if expiry == "idle"
            else {
                "created_at": now - timedelta(days=2),
                "expires_at": now - timedelta(seconds=1),
            }
        )
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(AuthSession).where(AuthSession.user_id.is_not(None)).values(**values)
            )
        assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_logout_only_revokes_the_current_device(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await register(first)
        assert (await login(first, payload)).status_code == 200
        assert (await login(second, payload)).status_code == 200
        assert (await post(first, "logout", {})).status_code == 200
        assert (await first.get("/api/v1/auth/me")).status_code == 401
        assert (await second.get("/api/v1/auth/me")).status_code == 200


async def test_logout_all_revokes_other_device_and_stale_csrf(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await register(first)
        assert (await login(first, payload)).status_code == 200
        assert (await login(second, payload)).status_code == 200
        old_csrf = await csrf(second)
        assert (await post(first, "logout-all", {})).status_code == 200
        assert (await second.get("/api/v1/auth/me")).status_code == 401
        result = await second.post(
            "/api/v1/auth/logout", json={}, headers={"X-CSRF-Token": old_csrf}
        )
        assert result.status_code == 403


async def test_csrf_token_cannot_be_used_with_another_session(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await register(first)
        assert (await login(first, payload)).status_code == 200
        other_token = await csrf(second)
        result = await first.post(
            "/api/v1/auth/logout", json={}, headers={"X-CSRF-Token": other_token}
        )
        assert result.status_code == 403
        assert (await first.get("/api/v1/auth/me")).status_code == 200


async def test_suspended_account_loses_access_and_cannot_login(auth_env):
    async with auth_env.client() as client:
        payload = await register(client)
        assert (await login(client, payload)).status_code == 200
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(User).values(status="suspended"))
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (await login(client, payload)).status_code == 401


async def test_staff_login_and_existing_session_are_blocked_until_mfa(auth_env):
    async with auth_env.client() as client:
        payload = await register(client)
        assert (await login(client, payload)).status_code == 200
        async with auth_env.engine.begin() as connection:
            user_id = await connection.scalar(select(User.id))
            await connection.execute(
                UserRole.__table__.insert().values(user_id=user_id, role="administrator")
            )
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (await login(client, payload)).status_code == 401


async def test_current_user_endpoint_never_selects_another_account(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await register(first, email="first@example.com")
        other = await register(second, email="second@example.com")
        mine = await login(first, payload)
        theirs = await login(second, other)
        result = await first.get("/api/v1/auth/me", params={"user_id": theirs.json()["id"]})
        assert result.json()["id"] == mine.json()["id"]
        assert "second@example.com" not in result.text
