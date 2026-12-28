import asyncio
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.phone_security import phone_code_digest
from app.models.auth import AuthAuditLog, AuthSession, PhoneChallenge, User
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_recovery import latest_token

pytestmark = pytest.mark.integration
PHONE = "+447700900123"
OTHER_PHONE = "+447700900456"


def sms(auth_env):
    result = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in (auth_env.mailbox / "sms").glob("*.json")
    ]
    return sorted(result, key=lambda item: item["created_at"])


def wrong_code(code):
    return code[:-1] + str((int(code[-1]) + 1) % 10)


async def account(client, auth_env, email="synthetic@example.com"):
    payload = await register(client, email=email)
    token = latest_token(auth_env, "verify_email")
    assert (await post(client, "email-verification/confirm", {"token": token})).status_code == 200
    assert (await login(client, payload)).status_code == 200
    return payload


async def request_code(client, phone=PHONE, password=PASSWORD):
    return await post(client, "phone-verification/request", {"phone": phone, "password": password})


async def confirm(client, code):
    return await post(client, "phone-verification/confirm", {"code": code})


async def status(client):
    return await client.get("/api/v1/auth/phone-verification")


async def allow_resend(auth_env):
    async with auth_env.engine.begin() as connection:
        await connection.execute(
            update(PhoneChallenge).values(created_at=datetime.now(UTC) - timedelta(seconds=61))
        )


async def test_initial_verification_normalizes_phone_stores_keyed_code_and_exposes_only_own_status(
    auth_env,
):
    async with auth_env.client() as client:
        await account(client, auth_env)
        response = await request_code(client, "+44 (7700) 900-123")
        assert response.status_code == 202
        message = sms(auth_env)[-1]
        code = message["code"]
        assert len(code) == 8 and code.isascii() and code.isdigit()
        assert code not in response.text
        pending = (await status(client)).json()
        assert pending["pending_phone"] == PHONE and pending["verified_phone"] is None
        assert pending["attempts_remaining"] == 5
        async with auth_env.engine.connect() as connection:
            row = (await connection.execute(select(PhoneChallenge.__table__))).one()
            assert row.expires_at - row.created_at == timedelta(minutes=5)
            assert row.code_digest != code
            assert row.code_digest == phone_code_digest(
                auth_env.phone_otp_key.get_secret_value(),
                row.id,
                row.user_id,
                row.session_id,
                PHONE,
                code,
            )
        assert (await confirm(client, code)).status_code == 200
        profile = (await client.get("/api/v1/auth/me")).json()
        assert profile["phone_verified"] is True and profile["email_verified"] is True
        assert "verified_phone" not in profile and profile["roles"] == ["tenant"]
        own = await status(client)
        assert own.json() == {
            "verified_phone": PHONE,
            "pending_phone": None,
            "expires_at": None,
            "attempts_remaining": 0,
            "sms_available": False,
            "confirm_needed": False,
        }
        assert "no-store" in own.headers["cache-control"] and code not in own.text
        assert (await confirm(client, code)).status_code == 400
        assert (await request_code(client, OTHER_PHONE)).status_code == 409
    async with auth_env.engine.connect() as connection:
        assert (
            await connection.scalar(
                select(func.count())
                .select_from(AuthAuditLog)
                .where(AuthAuditLog.action == "phone_verified")
            )
            == 1
        )


async def test_wrong_attempts_commit_across_app_restarts_and_lock_after_five(auth_env):
    async with auth_env.client() as client:
        await account(client, auth_env)
        assert (await request_code(client)).status_code == 202
        code = sms(auth_env)[-1]["code"]
        for _ in range(3):
            assert (await confirm(client, wrong_code(code))).status_code == 400
        assert (await status(client)).json()["attempts_remaining"] == 2
        cookies = client.cookies
    async with auth_env.client() as restarted:
        restarted.cookies.update(cookies)
        for _ in range(2):
            assert (await confirm(restarted, wrong_code(code))).status_code == 400
        assert (await confirm(restarted, code)).status_code == 400
        assert (await status(restarted)).json()["pending_phone"] is None
    async with auth_env.engine.connect() as connection:
        row = (await connection.execute(select(PhoneChallenge.__table__))).one()
        assert row.attempts == 5 and row.consumed_at is not None
        assert await connection.scalar(select(User.verified_phone)) is None


async def test_resend_cooldown_and_replacement_invalidate_previous_code(auth_env, monkeypatch):
    codes = iter(["01234567", "87654321"])
    monkeypatch.setattr("app.api.phone.new_phone_code", lambda: next(codes))
    async with auth_env.client() as client:
        await account(client, auth_env)
        assert (await request_code(client)).status_code == 202
        first = sms(auth_env)[-1]
        limited = await request_code(client)
        assert limited.status_code == 429 and 1 <= int(limited.headers["retry-after"]) <= 60
        assert len(sms(auth_env)) == 1
        await allow_resend(auth_env)
        assert (await request_code(client)).status_code == 202
        second = sms(auth_env)[-1]
        assert first["challenge_id"] != second["challenge_id"]
        assert (await confirm(client, first["code"])).status_code == 400
        assert (await confirm(client, second["code"])).status_code == 200


async def test_expired_code_and_get_cannot_verify_phone(auth_env):
    async with auth_env.client() as client:
        await account(client, auth_env)
        assert (await request_code(client)).status_code == 202
        code = sms(auth_env)[-1]["code"]
        assert (await client.get("/api/v1/auth/phone-verification/confirm")).status_code == 405
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(PhoneChallenge).values(
                    created_at=datetime.now(UTC) - timedelta(minutes=6),
                    expires_at=datetime.now(UTC) - timedelta(seconds=1),
                )
            )
        assert (await confirm(client, code)).status_code == 400
        assert (await status(client)).json()["pending_phone"] is None
        assert (await client.get("/api/v1/auth/me")).json()["phone_verified"] is False


async def test_code_is_bound_to_account_and_requesting_session(auth_env):
    async with auth_env.client() as first, auth_env.client() as second, auth_env.client() as other:
        payload = await account(first, auth_env)
        assert (await request_code(first)).status_code == 202
        code = sms(auth_env)[-1]["code"]
        assert (await login(second, payload)).status_code == 200
        assert (await confirm(second, code)).status_code == 400
        assert (await status(second)).json()["pending_phone"] is None
        await account(other, auth_env, email="other@example.com")
        assert (await confirm(other, code)).status_code == 400
        assert (await status(other)).json()["pending_phone"] is None
        assert (await status(first)).json()["attempts_remaining"] == 5
        assert (await confirm(first, code)).status_code == 200
        assert (await other.get("/api/v1/auth/me")).json()["phone_verified"] is False


async def test_concurrent_correct_confirmations_have_one_winner(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        await account(first, auth_env)
        assert (await request_code(first)).status_code == 202
        second.cookies.update(first.cookies)
        code = sms(auth_env)[-1]["code"]
        token = await csrf(first)
        replies = await asyncio.gather(
            *[
                client.post(
                    "/api/v1/auth/phone-verification/confirm",
                    json={"code": code},
                    headers={"X-CSRF-Token": token},
                )
                for client in (first, second)
            ]
        )
        assert sorted(reply.status_code for reply in replies) == [200, 400]


async def test_concurrent_number_claims_cannot_transfer_or_duplicate_ownership(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        await account(first, auth_env, email="first@example.com")
        await account(second, auth_env, email="second@example.com")
        assert (await request_code(first)).status_code == 202
        one = sms(auth_env)[-1]["code"]
        assert (await request_code(second)).status_code == 202
        two = sms(auth_env)[-1]["code"]
        one_csrf, two_csrf = await asyncio.gather(csrf(first), csrf(second))
        results = await asyncio.gather(
            first.post(
                "/api/v1/auth/phone-verification/confirm",
                json={"code": one},
                headers={"X-CSRF-Token": one_csrf},
            ),
            second.post(
                "/api/v1/auth/phone-verification/confirm",
                json={"code": two},
                headers={"X-CSRF-Token": two_csrf},
            ),
        )
        assert sorted(result.status_code for result in results) == [200, 400]
        failed = first if results[0].status_code == 400 else second
        await allow_resend(auth_env)
        before = len(sms(auth_env))
        assert (await request_code(failed)).status_code == 202
        assert len(sms(auth_env)) == before
        assert (await failed.get("/api/v1/auth/me")).json()["phone_verified"] is False
    async with auth_env.engine.connect() as connection:
        assert (
            await connection.scalar(
                select(func.count()).select_from(User).where(User.verified_phone == PHONE)
            )
            == 1
        )


@pytest.mark.parametrize("path", ["request", "confirm"])
async def test_anonymous_requests_and_unverified_email_are_denied(auth_env, path):
    payload = {"phone": PHONE, "password": PASSWORD} if path == "request" else {"code": "01234567"}
    async with auth_env.client() as client:
        assert (await post(client, f"phone-verification/{path}", payload)).status_code == 401
        assert (await status(client)).status_code == 401
        registration = await register(client)
        assert (await login(client, registration)).status_code == 200
        assert (await post(client, f"phone-verification/{path}", payload)).status_code == 403
        assert sms(auth_env) == []


async def test_recent_sign_in_needs_no_password_but_an_older_one_does(auth_env):
    # Decision 234: a sign-in within 15 minutes already proved it is the person.
    async with auth_env.client() as client:
        await account(client, auth_env)
        assert (await status(client)).json()["confirm_needed"] is False
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(AuthSession).values(created_at=datetime.now(UTC) - timedelta(minutes=16))
            )
        assert (await status(client)).json()["confirm_needed"] is True
        refused = await post(client, "phone-verification/request", {"phone": PHONE})
        assert refused.status_code == 401 and "confirm it's you" in refused.text
        assert sms(auth_env) == []
        assert (await request_code(client)).status_code == 202
        assert len(sms(auth_env)) == 1
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(AuthSession).values(created_at=datetime.now(UTC)))
            await connection.execute(delete(PhoneChallenge))
        fresh = await post(client, "phone-verification/request", {"phone": PHONE})
        assert fresh.status_code == 202 and len(sms(auth_env)) == 2


async def test_request_requires_current_password_and_does_not_change_existing_flags(auth_env):
    async with auth_env.client() as client:
        await account(client, auth_env)
        response = await request_code(client, password="Incorrect synthetic password")
        assert response.status_code == 401 and "Incorrect synthetic password" not in response.text
        assert sms(auth_env) == []
        assert (await client.get("/api/v1/auth/me")).json()["phone_verified"] is False


@pytest.mark.parametrize(
    "status_value,role",
    [
        ("suspended", "tenant"),
        ("closed", "tenant"),
        ("active", "administrator"),
        ("active", "founder_private"),
    ],
)
async def test_account_state_and_staff_roles_are_rechecked_before_confirmation(
    auth_env, status_value, role
):
    from app.models.auth import UserRole

    async with auth_env.client() as client:
        await account(client, auth_env)
        assert (await request_code(client)).status_code == 202
        code = sms(auth_env)[-1]["code"]
        token = await csrf(client)
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(User).values(status=status_value))
            await connection.execute(update(UserRole).values(role=role))
        assert (
            await client.post(
                "/api/v1/auth/phone-verification/confirm",
                json={"code": code},
                headers={"X-CSRF-Token": token},
            )
        ).status_code == 403
        assert (await status(client)).status_code == 401
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(User.verified_phone)) is None


async def test_request_and_confirmation_limits_persist_and_ignore_forwarded_ip(auth_env):
    async with auth_env.client(
        auth_phone_request_account_limit=1, auth_phone_confirm_ip_limit=1
    ) as client:
        await account(client, auth_env)
        assert (await request_code(client)).status_code == 202
        assert (await request_code(client)).status_code == 429
        assert (await confirm(client, wrong_code(sms(auth_env)[-1]["code"]))).status_code == 400
        cookies = client.cookies
    async with auth_env.client(
        auth_phone_request_account_limit=1, auth_phone_confirm_ip_limit=1
    ) as restarted:
        restarted.cookies.update(cookies)
        token = await csrf(restarted)
        response = await restarted.post(
            "/api/v1/auth/phone-verification/confirm",
            json={"code": sms(auth_env)[-1]["code"]},
            headers={"X-CSRF-Token": token, "X-Forwarded-For": "192.0.2.55"},
        )
        assert response.status_code == 429 and "retry-after" in response.headers
        assert (await request_code(restarted)).status_code == 429


async def test_number_and_ip_request_limits_cover_different_accounts(auth_env):
    async with (
        auth_env.client(auth_phone_request_number_limit=1, auth_phone_request_ip_limit=2) as first,
        auth_env.client(auth_phone_request_number_limit=1, auth_phone_request_ip_limit=2) as second,
    ):
        await account(first, auth_env, email="first@example.com")
        await account(second, auth_env, email="second@example.com")
        assert (await request_code(first)).status_code == 202
        assert (await request_code(second)).status_code == 429
        assert (await request_code(second, OTHER_PHONE)).status_code == 429


@pytest.mark.parametrize(
    "path,payload",
    [("request", {"phone": PHONE, "password": PASSWORD}), ("confirm", {"code": "01234567"})],
)
async def test_phone_mutations_require_csrf_origin_and_strict_inputs(auth_env, path, payload):
    async with auth_env.client() as client:
        await account(client, auth_env)
        route = f"/api/v1/auth/phone-verification/{path}"
        assert (await client.post(route, json=payload)).status_code == 403
        token = await csrf(client)
        assert (
            await client.post(
                route,
                json=payload,
                headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"},
            )
        ).status_code == 403
        for field in ("user_id", "phone_verified", "verified_phone", "role"):
            result = await post(
                client, f"phone-verification/{path}", {**payload, field: "injected"}
            )
            assert result.status_code == 422 and PASSWORD not in result.text


async def test_sms_failure_rolls_back_new_challenge_without_marking_phone_verified(
    auth_env, monkeypatch
):
    async with auth_env.client() as client:
        await account(client, auth_env)
        assert (await request_code(client)).status_code == 202
        old = sms(auth_env)[-1]["code"]
        await allow_resend(auth_env)
        monkeypatch.setattr(
            "app.services.local_sms.LocalSmsMailbox.deliver_code",
            AsyncMock(side_effect=OSError("SENSITIVE_SMS_ERROR")),
        )
        failed = await request_code(client, OTHER_PHONE)
        assert failed.status_code == 503 and "SENSITIVE_SMS_ERROR" not in failed.text
        assert (await client.get("/api/v1/auth/me")).json()["phone_verified"] is False
        assert (await confirm(client, old)).status_code == 200


async def test_missing_key_fails_closed_and_password_reset_invalidates_pending_phone_code(auth_env):
    async with auth_env.client(phone_otp_key=None) as client:
        await account(client, auth_env)
        assert (await request_code(client)).status_code == 503
        cookies = client.cookies
    async with auth_env.client() as client, auth_env.client() as recovery:
        client.cookies.update(cookies)
        assert (await request_code(client)).status_code == 202
        assert (
            await post(recovery, "password-reset/request", {"email": "synthetic@example.com"})
        ).status_code == 202
        token = latest_token(auth_env, "reset_password")
        assert (
            await post(
                recovery,
                "password-reset/confirm",
                {"token": token, "password": "Changed synthetic passphrase 2026!"},
            )
        ).status_code == 200
        assert (await status(client)).status_code == 401
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(PhoneChallenge.consumed_at)) is not None
        assert await connection.scalar(select(User.verified_phone)) is None


async def test_phone_schema_constraints_and_f04_migration_round_trip(auth_env):
    await migrate(auth_env.database_url, "downgrade", "0003_auth_challenges")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.client() as client:
        await account(client, auth_env)
        async with auth_env.engine.begin() as connection:
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(update(User).values(verified_phone=PHONE))
        assert (await request_code(client)).status_code == 202
        assert (await confirm(client, sms(auth_env)[-1]["code"])).status_code == 200


async def test_phone_request_does_not_need_a_second_simultaneous_database_connection(
    auth_env, monkeypatch
):
    from sqlalchemy.ext.asyncio import create_async_engine

    def single_connection(settings):
        return create_async_engine(
            settings.database_url.get_secret_value(), pool_size=1, max_overflow=0, pool_timeout=0.2
        )

    monkeypatch.setattr("app.main.create_database_engine", single_connection)
    async with auth_env.client() as client:
        await account(client, auth_env)
        assert (await request_code(client)).status_code == 202
        assert (await confirm(client, sms(auth_env)[-1]["code"])).status_code == 200


async def test_a_real_number_gets_a_plain_message_without_value_error(auth_env):
    async with auth_env.client() as client:
        await account(client, auth_env)
        status_view = (await status(client)).json()
        result = await request_code(client, "0803 123 4567")
        unusable = await request_code(client, "+15551234567")
    assert status_view["sms_available"] is False
    assert result.status_code == 422
    assert result.json()["detail"] == (
        "Text-message checks are not open yet. "
        "Only test numbers from +447700900000 to +447700900999 work for now."
    )
    assert unusable.status_code == 422
    assert unusable.json()["errors"] == [
        {"field": "phone", "message": "Enter a Nigerian mobile number, for example 0803 123 4567."}
    ]
    assert sms(auth_env) == []


TERMII = {"termii_api_key": "synthetic-termii-key", "termii_sender": "DWELLGRND"}


async def test_a_nigerian_number_is_texted_through_termii_and_verified(auth_env, monkeypatch):
    # Decision 213: with Termii set up, a real number gets a code; nothing reaches Termii here.
    sent = []

    async def fake_send(self, phone, code, challenge_id):
        sent.append((phone, code))

    monkeypatch.setattr("app.services.termii_sms.TermiiSms.deliver_code", fake_send)
    async with auth_env.client(**TERMII) as client:
        await account(client, auth_env)
        assert (await status(client)).json()["sms_available"] is True
        assert (await request_code(client, "0803 123 4567")).status_code == 202
        [(phone, code)] = sent
        assert phone == "+2348031234567"
        assert (await confirm(client, code)).status_code == 200
        assert (await status(client)).json()["verified_phone"] == "+2348031234567"
        assert (await client.get("/api/v1/auth/me")).json()["phone_verified"] is True
    assert sms(auth_env) == []
