import asyncio
import time
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.auth_security import secret_hash
from app.core.permissions import permissions_for
from app.models.auth import (
    AuthSession,
    MfaBackupCode,
    StaffInvite,
    StaffMfa,
    User,
    UserRole,
)
from app.services.mfa import provision_staff
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register

pytestmark = pytest.mark.integration


async def provision(auth_env, email="staff@example.com", role="administrator"):
    factory = async_sessionmaker(auth_env.engine, expire_on_commit=False)
    async with factory() as database, database.begin():
        token = await provision_staff(
            database, email=email, full_name="Synthetic Staff Member", password=PASSWORD, role=role
        )
    return {"email": email, "password": PASSWORD, "bootstrap_token": token}


async def start(client, payload):
    return await post(client, "mfa/enrollment/start", payload)


async def setup(client, payload):
    response = await start(client, payload)
    assert response.status_code == 200
    return response.json()


async def finish(client, value, code=None):
    return await post(
        client,
        "mfa/enrollment/confirm",
        {
            "enrollment_id": value["enrollment_id"],
            "code": code if code is not None else pyotp.TOTP(value["secret"]).now(),
        },
    )


async def staff_login(client, payload, code=None, remember=False):
    return await post(
        client,
        "login",
        {
            "email": payload["email"],
            "password": payload["password"],
            "remember_me": remember,
            **({"mfa_code": code} if code is not None else {}),
        },
    )


async def test_staff_setup_requires_confirmation_and_encrypted_factor_and_hashed_backups(
    auth_env,
):
    payload = await provision(auth_env)
    async with auth_env.client() as client:
        assert (await staff_login(client, payload)).status_code == 401
        value = await setup(client, payload)
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (
            await staff_login(client, payload, pyotp.TOTP(value["secret"]).now())
        ).status_code == 401
        response = await finish(client, value)
        assert response.status_code == 200
        codes = response.json()["backup_codes"]
        assert len(codes) == len(set(codes)) == 8 and all(len(code) == 32 for code in codes)
        assert "no-store" in response.headers["cache-control"]
        assert response.json()["account"]["roles"] == ["administrator"]
        assert (await client.get("/api/v1/auth/me")).status_code == 200
        security = (await client.get("/api/v1/auth/security")).json()
        assert security["staff_mfa"] is True and "auth_audit:read" in security["permissions"]
        assert "founder:private" not in security["permissions"]
        assert "secret" not in str(security) and codes[0] not in str(security)
    async with auth_env.engine.connect() as connection:
        factor = (await connection.execute(select(StaffMfa.__table__))).one()
        assert value["secret"] not in factor.secret_ciphertext
        assert factor.confirmed_at is not None and factor.last_counter is not None
        assert await connection.scalar(select(StaffInvite.consumed_at)) is not None
        stored = set((await connection.execute(select(MfaBackupCode.token_hash))).scalars())
        assert stored == {secret_hash(code) for code in codes}
        row = (
            await connection.execute(
                select(AuthSession.__table__).where(AuthSession.user_id.is_not(None))
            )
        ).one()
        assert row.mfa_authenticated_at is not None and row.role_fingerprint is not None


async def test_totp_replay_is_rejected_and_backup_code_is_single_use(auth_env):
    payload = await provision(auth_env)
    async with auth_env.client() as client:
        value = await setup(client, payload)
        code = pyotp.TOTP(value["secret"]).now()
        result = await finish(client, value, code)
        backup = result.json()["backup_codes"][0]
        assert (await post(client, "logout", {})).status_code == 200
        assert (await staff_login(client, payload, code)).status_code == 401
        assert (await staff_login(client, payload, backup)).status_code == 200
        assert (await post(client, "logout", {})).status_code == 200
        assert (await staff_login(client, payload, backup)).status_code == 401
    async with auth_env.engine.connect() as connection:
        assert (
            await connection.scalar(
                select(func.count())
                .select_from(MfaBackupCode)
                .where(MfaBackupCode.used_at.is_not(None))
            )
            == 1
        )


async def test_fresh_totp_login_ignores_remember_me_and_enforces_staff_lifetimes(
    auth_env, monkeypatch
):
    payload = await provision(auth_env)
    async with auth_env.client() as client:
        value = await setup(client, payload)
        assert (await finish(client, value)).status_code == 200
        assert (await post(client, "logout", {})).status_code == 200
        future = (int(time.time() // 30) + 2) * 30
        code = pyotp.TOTP(value["secret"]).at(future)
        monkeypatch.setattr("app.core.mfa_security.time.time", lambda: future)
        response = await staff_login(client, payload, code, remember=True)
        assert response.status_code == 200
        assert "max-age" not in response.headers["set-cookie"].lower()
        async with auth_env.engine.connect() as connection:
            rows = (
                await connection.execute(
                    select(AuthSession.__table__)
                    .where(AuthSession.user_id.is_not(None))
                    .order_by(AuthSession.created_at.desc())
                )
            ).all()
            assert rows[0].expires_at - rows[0].created_at == timedelta(hours=12)
            assert rows[0].idle_timeout_seconds == 900 and rows[0].remembered is False


@pytest.mark.parametrize(
    "which", ["absolute", "idle", "missing-proof", "role-change", "factor-removed", "suspended"]
)
async def test_staff_session_guards_recheck_each_request(auth_env, which):
    payload = await provision(auth_env)
    async with auth_env.client() as client:
        value = await setup(client, payload)
        assert (await finish(client, value)).status_code == 200
        async with auth_env.engine.begin() as connection:
            if which == "absolute":
                await connection.execute(
                    update(AuthSession)
                    .where(AuthSession.user_id.is_not(None))
                    .values(
                        created_at=datetime.now(UTC) - timedelta(hours=13),
                        expires_at=datetime.now(UTC) + timedelta(days=1),
                    )
                )
            elif which == "idle":
                await connection.execute(
                    update(AuthSession)
                    .where(AuthSession.user_id.is_not(None))
                    .values(
                        last_seen_at=datetime.now(UTC) - timedelta(minutes=16),
                        idle_timeout_seconds=86400,
                    )
                )
            elif which == "missing-proof":
                await connection.execute(update(AuthSession).values(mfa_authenticated_at=None))
            elif which == "role-change":
                await connection.execute(update(UserRole).values(role="privileged_administrator"))
            elif which == "factor-removed":
                await connection.execute(update(StaffMfa).values(confirmed_at=None))
            else:
                await connection.execute(update(User).values(status="suspended"))
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (await client.get("/api/v1/auth/security/audit")).status_code == 401


async def test_setup_cannot_be_completed_by_another_session_or_overwritten_after_confirmation(
    auth_env,
):
    payload = await provision(auth_env)
    async with auth_env.client() as first, auth_env.client() as second:
        value = await setup(first, payload)
        assert (await finish(second, value)).status_code == 400
        assert (await finish(first, value)).status_code == 200
        assert (await start(second, payload)).status_code == 401
        assert (await finish(second, value)).status_code == 400
        assert (await second.get("/api/v1/auth/me")).status_code == 401


async def test_setup_attempts_are_durable_and_expire_without_login(auth_env):
    payload = await provision(auth_env)
    async with auth_env.client() as client:
        value = await setup(client, payload)
        expected = pyotp.TOTP(value["secret"]).now()
        wrong = expected[:-1] + str((int(expected[-1]) + 1) % 10)
        # Exclude all three drift-window values so this test never guesses right.
        valid = {pyotp.TOTP(value["secret"]).at(time.time() + offset) for offset in (-30, 0, 30)}
        while wrong in valid:
            wrong = f"{(int(wrong) + 1) % 1_000_000:06d}"
        for _ in range(5):
            assert (await finish(client, value, wrong)).status_code == 400
        assert (await finish(client, value)).status_code == 400
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(StaffMfa.setup_attempts)) == 5
            assert await connection.scalar(select(StaffMfa.confirmed_at)) is None
        fresh = await setup(client, payload)
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(StaffMfa).values(
                    enrollment_expires_at=datetime.now(UTC) - timedelta(seconds=1)
                )
            )
        assert (await finish(client, fresh)).status_code == 400


@pytest.mark.parametrize(
    "variation", ["unknown", "password", "token", "expired", "ordinary", "inactive"]
)
async def test_setup_invitation_and_credentials_are_both_required(auth_env, variation):
    payload = await provision(auth_env)
    async with auth_env.client() as client:
        if variation == "unknown":
            payload = {**payload, "email": "unknown@example.com"}
        elif variation == "password":
            payload = {**payload, "password": "Wrong synthetic passphrase"}
        elif variation == "token":
            payload = {**payload, "bootstrap_token": "A" * 43}
        elif variation == "ordinary":
            basic = await register(client, email="tenant@example.com")
            payload = {**payload, "email": basic["email"]}
        else:
            async with auth_env.engine.begin() as connection:
                if variation == "inactive":
                    await connection.execute(update(User).values(status="suspended"))
                else:
                    await connection.execute(
                        update(StaffInvite).values(
                            created_at=datetime.now(UTC) - timedelta(days=2),
                            expires_at=datetime.now(UTC) - timedelta(seconds=1),
                        )
                    )
        response = await start(client, payload)
        assert response.status_code == 401 and response.json()["detail"].startswith(
            "Staff setup could not"
        )


async def test_duplicate_provisioning_never_promotes_existing_account(auth_env):
    async with auth_env.client() as client:
        await register(client, email="staff@example.com")
    with pytest.raises(ValueError, match="promoted or overwritten"):
        await provision(auth_env)
    async with auth_env.engine.connect() as connection:
        assert set((await connection.execute(select(UserRole.role))).scalars()) == {"tenant"}


@pytest.mark.parametrize(
    "role", ["field_reporter", "property_verifier", "founder_private", "research_analyst", "tenant"]
)
async def test_audit_guard_denies_non_administrators_and_founder_is_not_an_admin_shortcut(
    auth_env, role
):
    if role == "research_analyst":
        # M2 role is not provisioned by the local M1 command. Its policy is still deny-by-default.
        assert "auth_audit:read" not in permissions_for([role])
        return
    async with auth_env.client() as client:
        if role == "tenant":
            payload = await register(client)
            assert (await login(client, payload)).status_code == 200
        else:
            payload = await provision(auth_env, role=role)
            value = await setup(client, payload)
            assert (await finish(client, value)).status_code == 200
        assert (await client.get("/api/v1/auth/security/audit")).status_code == 403
        own = (await client.get("/api/v1/auth/security")).json()
        assert ("founder:private" in own["permissions"]) == (role == "founder_private")


async def test_administrator_audit_is_paginated_sanitized_and_excludes_founder_actors(auth_env):
    founder = await provision(auth_env, email="founder@example.com", role="founder_private")
    admin = await provision(auth_env, email="admin@example.com", role="privileged_administrator")
    async with auth_env.client() as client:
        value = await setup(client, admin)
        assert (await finish(client, value)).status_code == 200
        response = await client.get("/api/v1/auth/security/audit", params={"page_size": 1})
        assert response.status_code == 200 and len(response.json()["items"]) == 1
        assert "secret" not in response.text and "password" not in response.text
        all_rows = (
            await client.get("/api/v1/auth/security/audit", params={"page_size": 100})
        ).json()["items"]
        async with auth_env.engine.connect() as connection:
            founder_id = await connection.scalar(
                select(User.id).where(User.email == founder["email"])
            )
        assert all(row["user_id"] != str(founder_id) for row in all_rows)
        assert (
            await client.get("/api/v1/auth/security/audit", params={"page_size": 101})
        ).status_code == 422
        assert (
            "founder:private"
            not in (await client.get("/api/v1/auth/security")).json()["permissions"]
        )


async def test_concurrent_backup_code_use_has_one_winner(auth_env):
    payload = await provision(auth_env)
    async with auth_env.client() as first, auth_env.client() as second:
        value = await setup(first, payload)
        result = await finish(first, value)
        code = result.json()["backup_codes"][0]
        assert (await post(first, "logout", {})).status_code == 200
        tokens = await asyncio.gather(csrf(first), csrf(second))
        body = {"email": payload["email"], "password": PASSWORD, "mfa_code": code}
        responses = await asyncio.gather(
            *[
                client.post("/api/v1/auth/login", json=body, headers={"X-CSRF-Token": token})
                for client, token in zip((first, second), tokens, strict=True)
            ]
        )
        assert sorted(response.status_code for response in responses) == [200, 401]


async def test_staff_logout_all_and_wrong_key_fail_closed(auth_env):
    payload = await provision(auth_env)
    async with auth_env.client() as first, auth_env.client() as second:
        value = await setup(first, payload)
        result = await finish(first, value)
        codes = result.json()["backup_codes"]
        assert (await staff_login(second, payload, codes[0])).status_code == 200
        assert (await post(first, "logout-all", {})).status_code == 200
        assert (await second.get("/api/v1/auth/me")).status_code == 401
    async with auth_env.client(mfa_encryption_key=None) as client:
        assert (await start(client, payload)).status_code == 503
        assert (await staff_login(client, payload, codes[1])).status_code == 503


async def test_new_mfa_endpoints_require_csrf_and_reject_role_or_verified_injection(auth_env):
    payload = await provision(auth_env)
    async with auth_env.client() as client:
        assert (
            await client.post("/api/v1/auth/mfa/enrollment/start", json=payload)
        ).status_code == 403
        token = await csrf(client)
        assert (
            await client.post(
                "/api/v1/auth/mfa/enrollment/start",
                json=payload,
                headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"},
            )
        ).status_code == 403
        assert (await start(client, {**payload, "role": "founder_private"})).status_code == 422
        value = await setup(client, payload)
        assert (
            await post(
                client,
                "mfa/enrollment/confirm",
                {
                    "enrollment_id": value["enrollment_id"],
                    "code": pyotp.TOTP(value["secret"]).now(),
                    "mfa_authenticated": True,
                },
            )
        ).status_code == 422
        assert (await client.get("/api/v1/auth/mfa/backup-codes")).status_code == 404


async def test_mfa_setup_and_confirmation_quotas_survive_restarts(auth_env):
    payload = await provision(auth_env)
    async with auth_env.client(auth_mfa_enroll_account_limit=1) as client:
        value = await setup(client, payload)
    async with auth_env.client(auth_mfa_enroll_account_limit=1) as client:
        limited = await start(client, payload)
        assert limited.status_code == 429 and "retry-after" in limited.headers
    async with auth_env.client(auth_mfa_confirm_ip_limit=1) as client:
        assert (await finish(client, value)).status_code == 400
        assert (await finish(client, value)).status_code == 429


async def test_f05_migration_roundtrip_drift_and_ordinary_role_fingerprints(auth_env):
    await migrate(auth_env.database_url, "downgrade", "0004_phone_verification")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.client() as client:
        payload = await register(client)
        assert (await login(client, payload)).status_code == 200
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(UserRole).values(role="landlord"))
        assert (await client.get("/api/v1/auth/me")).status_code == 401
