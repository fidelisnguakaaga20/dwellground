import asyncio
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import func, select, update

from app.core.auth_security import password_matches, secret_hash
from app.models.auth import AuthAuditLog, AuthChallenge, User, UserRole
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register

pytestmark = pytest.mark.integration
NEW_PASSWORD = "Changed synthetic passphrase 2026!"


def messages(auth_env, purpose=None):
    result = [
        json.loads(path.read_text(encoding="utf-8")) for path in auth_env.mailbox.glob("*.json")
    ]
    return sorted(
        [item for item in result if purpose is None or item["purpose"] == purpose],
        key=lambda item: item["created_at"],
    )


def latest_token(auth_env, purpose):
    return parse_qs(urlsplit(messages(auth_env, purpose)[-1]["link"]).fragment)["token"][0]


async def request_reset(client, email="synthetic@example.com"):
    result = await post(client, "password-reset/request", {"email": email})
    assert result.status_code == 202
    return result


async def test_verification_is_single_use_purpose_bound_and_does_not_verify_phone(auth_env):
    async with auth_env.client() as client:
        payload = await register(client)
        token = latest_token(auth_env, "verify_email")
        async with auth_env.engine.connect() as connection:
            row = (await connection.execute(select(AuthChallenge.__table__))).one()
            assert row.token_hash == secret_hash(token) and token != row.token_hash
            assert row.purpose == "verify_email"
            assert row.expires_at - row.created_at == timedelta(hours=24)
            assert row.consumed_at is None
        wrong = await post(
            client, "password-reset/confirm", {"token": token, "password": NEW_PASSWORD}
        )
        assert wrong.status_code == 400
        result = await post(client, "email-verification/confirm", {"token": token})
        assert result.status_code == 200 and token not in result.text
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (
            await post(client, "email-verification/confirm", {"token": token})
        ).status_code == 400
        profile = (await login(client, payload)).json()
        assert profile["email_verified"] is True and profile["phone_verified"] is False
        assert profile["roles"] == ["tenant"]
    async with auth_env.engine.connect() as connection:
        assert (
            await connection.scalar(
                select(func.count())
                .select_from(AuthAuditLog)
                .where(AuthAuditLog.action == "email_verified")
            )
            == 1
        )


async def test_reset_changes_hash_revokes_all_devices_and_every_outstanding_challenge(auth_env):
    async with (
        auth_env.client() as first,
        auth_env.client() as second,
        auth_env.client() as recovery,
    ):
        payload = await register(first)
        verify_token = latest_token(auth_env, "verify_email")
        assert (await login(first, payload)).status_code == 200
        assert (await login(second, payload, remember=True)).status_code == 200
        await request_reset(recovery)
        token = latest_token(auth_env, "reset_password")
        async with auth_env.engine.connect() as connection:
            row = (
                await connection.execute(
                    select(AuthChallenge.__table__).where(AuthChallenge.purpose == "reset_password")
                )
            ).one()
            assert row.expires_at - row.created_at == timedelta(minutes=15)
        # Requesting reset does not revoke sessions or change the password.
        assert (await first.get("/api/v1/auth/me")).status_code == 200
        old_cookie = first.cookies.get("dwellground_session")
        response = await post(
            recovery, "password-reset/confirm", {"token": token, "password": NEW_PASSWORD}
        )
        assert response.status_code == 200
        assert NEW_PASSWORD not in response.text and token not in response.text
        assert "Max-Age=0" in response.headers["set-cookie"]
        assert (await first.get("/api/v1/auth/me")).status_code == 401
        assert (await second.get("/api/v1/auth/me")).status_code == 401
        assert (await recovery.get("/api/v1/auth/me")).status_code == 401
        first.cookies.set("dwellground_session", old_cookie)
        assert (await first.get("/api/v1/auth/me")).status_code == 401
        assert (
            await post(
                recovery, "password-reset/confirm", {"token": token, "password": NEW_PASSWORD}
            )
        ).status_code == 400
        assert (
            await post(recovery, "email-verification/confirm", {"token": verify_token})
        ).status_code == 400
        assert (await login(recovery, payload)).status_code == 401
        profile = (await login(recovery, {**payload, "password": NEW_PASSWORD})).json()
        assert profile["email_verified"] is False
    async with auth_env.engine.connect() as connection:
        row = (await connection.execute(select(User.__table__))).one()
        assert password_matches(row.password_hash, NEW_PASSWORD)
        assert not password_matches(row.password_hash, PASSWORD)
        assert (
            await connection.scalar(
                select(func.count())
                .select_from(AuthAuditLog)
                .where(AuthAuditLog.action == "password_reset")
            )
            == 1
        )
    notification = messages(auth_env, "password_changed")
    assert len(notification) == 1 and notification[0]["link"] is None
    assert NEW_PASSWORD not in json.dumps(notification)


@pytest.mark.parametrize(
    "purpose,path", [("verify_email", "email-verification"), ("reset_password", "password-reset")]
)
async def test_reissue_expires_old_link_and_concurrent_confirmations_have_one_winner(
    auth_env, purpose, path
):
    async with auth_env.client() as first, auth_env.client() as second:
        await register(first)
        if purpose == "reset_password":
            await request_reset(first)
        old = latest_token(auth_env, purpose)
        assert (
            await post(first, f"{path}/request", {"email": "SYNTHETIC@example.com"})
        ).status_code == 202
        new = latest_token(auth_env, purpose)
        assert new != old
        extra = {"password": NEW_PASSWORD} if purpose == "reset_password" else {}
        assert (await post(first, f"{path}/confirm", {"token": old, **extra})).status_code == 400
        one, two = await asyncio.gather(csrf(first), csrf(second))
        results = await asyncio.gather(
            first.post(
                f"/api/v1/auth/{path}/confirm",
                json={"token": new, **extra},
                headers={"X-CSRF-Token": one},
            ),
            second.post(
                f"/api/v1/auth/{path}/confirm",
                json={"token": new, **extra},
                headers={"X-CSRF-Token": two},
            ),
        )
        assert sorted(result.status_code for result in results) == [200, 400]


@pytest.mark.parametrize(
    "purpose,path", [("verify_email", "email-verification"), ("reset_password", "password-reset")]
)
async def test_expired_tokens_cannot_change_account_and_get_never_consumes(auth_env, purpose, path):
    async with auth_env.client() as client:
        await register(client)
        if purpose == "reset_password":
            await request_reset(client)
        token = latest_token(auth_env, purpose)
        assert (await client.get(f"/api/v1/auth/{path}/confirm")).status_code == 405
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(AuthChallenge).values(
                    created_at=datetime.now(UTC) - timedelta(days=2),
                    expires_at=datetime.now(UTC) - timedelta(seconds=1),
                )
            )
        extra = {"password": NEW_PASSWORD} if purpose == "reset_password" else {}
        result = await post(client, f"{path}/confirm", {"token": token, **extra})
        assert result.status_code == 400
        async with auth_env.engine.connect() as connection:
            row = (await connection.execute(select(User.__table__))).one()
            assert row.email_verified_at is None and password_matches(row.password_hash, PASSWORD)


@pytest.mark.parametrize("path", ["email-verification", "password-reset"])
async def test_request_responses_do_not_disclose_existing_accounts_or_tokens(auth_env, path):
    async with auth_env.client() as client:
        await register(client)
        known = await post(client, f"{path}/request", {"email": "synthetic@example.com"})
        unknown = await post(client, f"{path}/request", {"email": "missing@example.com"})
        assert known.status_code == unknown.status_code == 202
        assert known.json() == unknown.json()
        assert "no-store" in known.headers["cache-control"]
        assert "token" not in known.json()
        assert (await client.get("/api/v1/auth/mailbox")).status_code == 404


@pytest.mark.parametrize(
    "status,role",
    [
        ("suspended", "tenant"),
        ("closed", "tenant"),
        ("active", "administrator"),
        ("active", "founder_private"),
    ],
)
async def test_disabled_or_staff_accounts_cannot_request_or_consume_recovery(
    auth_env, status, role
):
    async with auth_env.client() as client:
        payload = await register(client)
        verify_token = latest_token(auth_env, "verify_email")
        await request_reset(client)
        reset_token = latest_token(auth_env, "reset_password")
        before = len(messages(auth_env))
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(User).values(status=status))
            await connection.execute(update(UserRole).values(role=role))
        await request_reset(client)
        assert (
            await post(client, "email-verification/request", {"email": payload["email"]})
        ).status_code == 202
        assert len(messages(auth_env)) == before
        assert (
            await post(
                client, "password-reset/confirm", {"token": reset_token, "password": NEW_PASSWORD}
            )
        ).status_code == 400
        assert (
            await post(client, "email-verification/confirm", {"token": verify_token})
        ).status_code == 400
        assert (await login(client, payload)).status_code == 401


async def test_verified_account_is_not_mailed_again_and_reset_preserves_verified_status(auth_env):
    async with auth_env.client() as client:
        payload = await register(client)
        token = latest_token(auth_env, "verify_email")
        assert (await login(client, payload)).status_code == 200
        assert (
            await post(client, "email-verification/confirm", {"token": token})
        ).status_code == 200
        before = len(messages(auth_env))
        assert (
            await post(client, "email-verification/request", {"email": payload["email"]})
        ).status_code == 202
        assert len(messages(auth_env)) == before
        await request_reset(client)
        token = latest_token(auth_env, "reset_password")
        assert (
            await post(client, "password-reset/confirm", {"token": token, "password": NEW_PASSWORD})
        ).status_code == 409
        assert (await post(client, "logout", {})).status_code == 200
        assert (
            await post(client, "password-reset/confirm", {"token": token, "password": NEW_PASSWORD})
        ).status_code == 200
        assert (await login(client, {**payload, "password": NEW_PASSWORD})).json()[
            "email_verified"
        ] is True


async def test_cross_account_confirmation_and_changed_email_are_rejected(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        await register(first, email="first@example.com")
        token = latest_token(auth_env, "verify_email")
        other = await register(second, email="second@example.com")
        assert (await login(second, other)).status_code == 200
        assert (
            await post(second, "email-verification/confirm", {"token": token})
        ).status_code == 400
        before = len(messages(auth_env))
        await post(second, "email-verification/request", {"email": "first@example.com"})
        assert len(messages(auth_env)) == before
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(User)
                .where(User.email == "first@example.com")
                .values(email="changed@example.com")
            )
        assert (
            await post(first, "email-verification/confirm", {"token": token})
        ).status_code == 400


async def test_invalid_inputs_cannot_consume_reset_or_echo_secrets(auth_env):
    async with auth_env.client() as client:
        await register(client)
        await request_reset(client)
        token = latest_token(auth_env, "reset_password")
        for password in ("short", "x" * 129, "passwordpassword"):
            result = await post(
                client, "password-reset/confirm", {"token": token, "password": password}
            )
            assert (
                result.status_code == 422
                and token not in result.text
                and password not in result.text
            )
        injected = await post(
            client,
            "password-reset/confirm",
            {"token": token, "password": NEW_PASSWORD, "email_verified": True},
        )
        assert injected.status_code == 422
        invalid = await post(client, "email-verification/confirm", {"token": "秘密"})
        assert invalid.status_code == 422
        assert (
            await post(
                client,
                "password-reset/confirm",
                {"token": token, "password": " " + NEW_PASSWORD + " "},
            )
        ).status_code == 200
        assert (
            await login(
                client, {"email": "synthetic@example.com", "password": " " + NEW_PASSWORD + " "}
            )
        ).status_code == 200


async def test_unknown_tokens_do_not_invalidate_valid_link_and_consume_limit_persists(auth_env):
    async with auth_env.client(auth_challenge_consume_limit=2) as client:
        await register(client)
        token = latest_token(auth_env, "verify_email")
        for _ in range(2):
            assert (
                await post(client, "email-verification/confirm", {"token": "A" * 43})
            ).status_code == 400
    async with auth_env.client(auth_challenge_consume_limit=2) as client:
        result = await post(client, "email-verification/confirm", {"token": token})
        assert result.status_code == 429 and "retry-after" in result.headers
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(AuthChallenge.consumed_at)) is None


async def test_request_limits_apply_to_unknown_accounts_normalized_email_and_forged_ip(auth_env):
    async with auth_env.client(auth_challenge_account_limit=1, auth_challenge_ip_limit=2) as client:
        assert (
            await post(client, "password-reset/request", {"email": "UNKNOWN@example.com"})
        ).status_code == 202
        assert (
            await post(client, "password-reset/request", {"email": " unknown@EXAMPLE.com "})
        ).status_code == 429
        token = await csrf(client)
        result = await client.post(
            "/api/v1/auth/password-reset/request",
            json={"email": "other@example.com"},
            headers={"X-CSRF-Token": token, "X-Forwarded-For": "192.0.2.99"},
        )
        assert result.status_code == 429


@pytest.mark.parametrize(
    "path,payload",
    [
        ("email-verification/request", {"email": "synthetic@example.com"}),
        ("password-reset/request", {"email": "synthetic@example.com"}),
        ("email-verification/confirm", {"token": "A" * 43}),
        ("password-reset/confirm", {"token": "A" * 43, "password": NEW_PASSWORD}),
    ],
)
async def test_every_new_operation_requires_csrf_and_allowed_origin(auth_env, path, payload):
    async with auth_env.client() as client:
        assert (await client.post(f"/api/v1/auth/{path}", json=payload)).status_code == 403
        token = await csrf(client)
        response = await client.post(
            f"/api/v1/auth/{path}",
            json=payload,
            headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"},
        )
        assert response.status_code == 403 and "no-store" in response.headers["cache-control"]


async def test_mail_write_failure_rolls_back_challenge_and_password_mutations(
    auth_env, monkeypatch
):
    async with auth_env.client() as client:
        payload = await register(client)
        await request_reset(client)
        token = latest_token(auth_env, "reset_password")
        failure = AsyncMock(side_effect=OSError("SENSITIVE_MAIL_ERROR"))
        monkeypatch.setattr("app.services.local_mail.LocalMailbox.deliver", failure)
        response = await post(
            client, "password-reset/confirm", {"token": token, "password": NEW_PASSWORD}
        )
        assert response.status_code == 503 and "SENSITIVE_MAIL_ERROR" not in response.text
        assert (await login(client, payload)).status_code == 200
        assert (await post(client, "logout", {})).status_code == 200
        assert (
            await post(client, "password-reset/request", {"email": payload["email"]})
        ).status_code == 503
        async with auth_env.engine.connect() as connection:
            challenge = (
                await connection.execute(
                    select(AuthChallenge.__table__).where(
                        AuthChallenge.token_hash == secret_hash(token)
                    )
                )
            ).one()
            assert challenge.consumed_at is None
            assert (
                await connection.scalar(
                    select(func.count())
                    .select_from(AuthAuditLog)
                    .where(AuthAuditLog.action == "password_reset")
                )
                == 0
            )


async def test_f03_migration_round_trip_drift_and_isolated_schema(auth_env):
    await migrate(auth_env.database_url, "downgrade", "0002_auth_accounts")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.client() as client:
        assert (await client.get("/api/v1/health/ready")).status_code == 200
        await register(client)
        assert len(messages(auth_env, "verify_email")) == 1
