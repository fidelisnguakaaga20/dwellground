import pytest
from sqlalchemy import func, select, text

from app.models.auth import AuthRateLimit, User
from tests.auth.support import PASSWORD, csrf, login, register

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("origin", [None, "https://evil.invalid", "null"])
async def test_mutations_require_an_explicit_allowed_origin(auth_env, origin):
    async with auth_env.client() as client:
        token = await csrf(client)
        if origin is None:
            del client.headers["Origin"]
        else:
            client.headers["Origin"] = origin
        result = await client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Synthetic Resident",
                "email": "origin@example.com",
                "password": PASSWORD,
            },
            headers={"X-CSRF-Token": token},
        )
        assert result.status_code == 403
        assert "no-store" in result.headers["cache-control"]


@pytest.mark.parametrize(
    "media_type", ["text/plain", "application/x-www-form-urlencoded", "application/jsonp"]
)
async def test_non_json_content_types_are_rejected(auth_env, media_type):
    async with auth_env.client() as client:
        result = await client.post(
            "/api/v1/auth/login", content="{}", headers={"Content-Type": media_type}
        )
        assert result.status_code == 415


async def test_missing_and_invalid_csrf_cannot_create_an_account(auth_env):
    async with auth_env.client() as client:
        await csrf(client)
        payload = {
            "full_name": "Synthetic Resident",
            "email": "csrf@example.com",
            "password": PASSWORD,
        }
        missing = await client.post("/api/v1/auth/register", json=payload)
        invalid = await client.post(
            "/api/v1/auth/register", json=payload, headers={"X-CSRF-Token": "0" * 64}
        )
        non_ascii = await client.post(
            "/api/v1/auth/register", json=payload, headers=[(b"X-CSRF-Token", b"\xe9" * 64)]
        )
        assert [missing.status_code, invalid.status_code, non_ascii.status_code] == [403, 403, 403]
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(User)) == 0


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
async def test_untrusted_fetch_metadata_cannot_bootstrap_csrf(auth_env, site):
    async with auth_env.client() as client:
        result = await client.get("/api/v1/auth/csrf", headers={"Sec-Fetch-Site": site})
        assert result.status_code == 403


async def test_body_limit_checks_actual_stream_even_if_length_header_lies(auth_env):
    async with auth_env.client() as client:
        result = await client.post(
            "/api/v1/auth/register",
            content=b"x" * 20000,
            headers={
                "Content-Type": "application/json",
                "Content-Length": "1",
            },
        )
        assert result.status_code == 413


async def test_chunked_body_is_bounded_and_malformed_json_is_sanitized(auth_env):
    async with auth_env.client() as client:

        async def chunks():
            yield b"x" * 10000
            yield b"y" * 10000

        large = await client.post(
            "/api/v1/auth/register", content=chunks(), headers={"Content-Type": "application/json"}
        )
        assert large.status_code == 413
        malformed = await client.post(
            "/api/v1/auth/register",
            content='{"password":"SYNTHETIC_UNIQUE_MARKER"',
            headers={"Content-Type": "application/json"},
        )
        assert malformed.status_code == 422
        assert "SYNTHETIC_UNIQUE_MARKER" not in malformed.text
        assert "input" not in malformed.text


async def test_secure_configuration_uses_host_only_secure_cookies(auth_env):
    async with auth_env.client(
        auth_cookie_secure=True, auth_allowed_origins=["https://testserver"]
    ) as client:
        payload = await register(client)
        response = await login(client, payload)
        assert response.status_code == 200
        header = response.headers["set-cookie"]
        assert bool(header.startswith("__Host-dwellground_session="))
        assert bool("Secure" in header and "HttpOnly" in header and "Domain=" not in header)
        assert (await client.get("/api/v1/auth/me")).status_code == 200


async def test_failed_logins_commit_limits_across_app_restarts(auth_env):
    async with auth_env.client(auth_login_account_limit=2) as client:
        payload = await register(client)
        bad = {**payload, "password": "Wrong synthetic passphrase"}
        assert (await login(client, bad)).status_code == 401
        assert (await login(client, bad)).status_code == 401
    async with auth_env.client(auth_login_account_limit=2) as restarted:
        result = await login(restarted, payload)
        assert result.status_code == 429
        assert 1 <= int(result.headers["retry-after"]) <= 900


async def test_source_limit_ignores_forged_forwarded_headers(auth_env):
    async with auth_env.client(auth_login_ip_limit=2) as client:
        for index in range(3):
            token = await csrf(client)
            result = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": f"unknown{index}@example.com",
                    "password": PASSWORD,
                },
                headers={"X-CSRF-Token": token, "X-Forwarded-For": f"192.0.2.{index + 1}"},
            )
            assert result.status_code == (401 if index < 2 else 429)


async def test_limit_window_can_expire_without_manual_unlock(auth_env):
    async with auth_env.client(auth_login_account_limit=1) as client:
        payload = {"email": "unknown@example.com", "password": PASSWORD}
        assert (await login(client, payload)).status_code == 401
        assert (await login(client, payload)).status_code == 429
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                text(
                    "UPDATE auth_rate_limits SET window_started_at = now() - interval '16 minutes'"
                )
            )
        assert (await login(client, payload)).status_code == 401


async def test_csrf_bootstrap_and_registration_have_independent_limits(auth_env):
    async with auth_env.client(auth_csrf_ip_limit=2) as client:
        assert (await client.get("/api/v1/auth/csrf")).status_code == 200
        assert (await client.get("/api/v1/auth/csrf")).status_code == 200
        assert (await client.get("/api/v1/auth/csrf")).status_code == 429
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(func.max(AuthRateLimit.attempts))) == 3


async def test_concurrent_attempts_cannot_reset_rate_counter(auth_env):
    import asyncio

    async with (
        auth_env.client(auth_login_account_limit=2) as first,
        auth_env.client(auth_login_account_limit=2) as second,
    ):
        one, two = await asyncio.gather(csrf(first), csrf(second))
        payload = {"email": "race-limit@example.com", "password": PASSWORD}
        replies = await asyncio.gather(
            first.post("/api/v1/auth/login", json=payload, headers={"X-CSRF-Token": one}),
            second.post("/api/v1/auth/login", json=payload, headers={"X-CSRF-Token": two}),
        )
        assert sorted(response.status_code for response in replies) == [401, 401]
        assert (await login(first, payload)).status_code == 429


async def test_auth_migration_round_trip_matches_models(auth_env):
    from tests.auth.support import migrate

    await migrate(auth_env.database_url, "downgrade", "0001_foundation")
    async with auth_env.client() as client:
        assert (await client.get("/api/v1/health/ready")).status_code == 503
        failed = await client.get("/api/v1/auth/csrf")
        assert failed.status_code == 503
        assert "SELECT" not in failed.text and "postgresql" not in failed.text
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.client() as client:
        assert (await client.get("/api/v1/health/ready")).status_code == 200
