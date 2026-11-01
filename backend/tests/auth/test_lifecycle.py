import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.models.auth import (
    AccountClosureRequest,
    AccountLifecycleEvent,
    AuthChallenge,
    AuthSession,
    PhoneChallenge,
    User,
    UserRole,
)
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_mfa import finish, provision, setup

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/admin/accounts"


async def administrator(auth_env, client, email="admin@example.com", role="administrator"):
    payload = await provision(auth_env, email=email, role=role)
    result = await finish(client, await setup(client, payload))
    assert result.status_code == 200
    return payload


async def change(client, user_id, status="suspended", version=0, **extra):
    return await post(
        client,
        f"admin/accounts/{user_id}/status",
        {"status": status, "expected_version": version, "reason": "security_review", **extra},
    )


async def pending_challenges(auth_env, user_id):
    now = datetime.now(UTC)
    async with auth_env.engine.begin() as connection:
        session_id = await connection.scalar(
            select(AuthSession.id).where(AuthSession.user_id == user_id)
        )
        await connection.execute(
            PhoneChallenge.__table__.insert().values(
                id=uuid.uuid4(),
                user_id=user_id,
                session_id=session_id,
                phone="+447700900123",
                code_digest="0" * 64,
                attempts=0,
                created_at=now,
                expires_at=now + timedelta(minutes=5),
            )
        )


async def assert_revoked(auth_env, user_id):
    async with auth_env.engine.connect() as connection:
        for model, column in (
            (AuthSession, AuthSession.revoked_at),
            (AuthChallenge, AuthChallenge.consumed_at),
            (PhoneChallenge, PhoneChallenge.consumed_at),
        ):
            assert (
                await connection.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.user_id == user_id, column.is_(None))
                )
                == 0
            )


async def test_closure_requires_password_and_revokes_every_device_and_pending_challenge(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await register(first)
        assert (await login(first, payload, remember=True)).status_code == 200
        assert (await login(second, payload)).status_code == 200
        user_id = uuid.UUID((await first.get("/api/v1/auth/me")).json()["id"])
        await pending_challenges(auth_env, user_id)
        wrong = await post(first, "closure-request", {"password": "Wrong", "confirmation": "CLOSE"})
        assert wrong.status_code == 400
        assert (await second.get("/api/v1/auth/me")).status_code == 200
        result = await post(
            first, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
        )
        assert result.status_code == 202 and "not been erased" in result.json()["message"]
        assert "no-store" in result.headers["cache-control"]
        assert "max-age=0" in result.headers["set-cookie"].lower()
        assert (await first.get("/api/v1/auth/me")).status_code == 401
        assert (await second.get("/api/v1/auth/me")).status_code == 401
        assert (await login(first, payload)).status_code == 401
    await assert_revoked(auth_env, user_id)
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(User.status).where(User.id == user_id)) == "closed"
        assert await connection.scalar(select(func.count()).select_from(AccountClosureRequest)) == 1
        event = (await connection.execute(select(AccountLifecycleEvent.__table__))).one()
        assert event.user_id == event.actor_user_id == user_id
        assert event.action == "closure_requested" and event.reason == "user_requested"
        assert event.version == 1 and PASSWORD not in str(event)


async def test_suspend_reactivate_never_restores_old_sessions_or_tokens(auth_env):
    async with auth_env.client() as admin, auth_env.client() as first, auth_env.client() as second:
        await administrator(auth_env, admin)
        payload = await register(first)
        assert (await login(first, payload)).status_code == 200
        assert (await login(second, payload, remember=True)).status_code == 200
        user_id = uuid.UUID((await first.get("/api/v1/auth/me")).json()["id"])
        await pending_challenges(auth_env, user_id)
        response = await change(admin, user_id)
        assert response.status_code == 200 and response.json()["version"] == 1
        assert response.json()["status"] == "suspended"
        assert (await first.get("/api/v1/auth/me")).status_code == 401
        assert (await login(first, payload)).status_code == 401
        await assert_revoked(auth_env, user_id)
        response = await change(admin, user_id, "active", 1)
        assert response.status_code == 200 and response.json()["version"] == 2
        assert (await second.get("/api/v1/auth/me")).status_code == 401
        await assert_revoked(auth_env, user_id)
        assert (await login(first, payload)).status_code == 200
        events = (await admin.get(f"{ROOT}/{user_id}/events")).json()["items"]
        assert [event["action"] for event in events] == ["reactivated", "suspended"]
        assert all(event["actor_user_id"] != str(user_id) for event in events)
        assert all(
            set(event)
            == {"id", "actor_user_id", "user_id", "action", "reason", "version", "created_at"}
            for event in events
        )


@pytest.mark.parametrize(
    "role", ["tenant", "field_reporter", "property_verifier", "founder_private"]
)
async def test_management_denies_non_administrators(auth_env, role):
    async with auth_env.client() as client:
        if role == "tenant":
            payload = await register(client)
            assert (await login(client, payload)).status_code == 200
        else:
            await administrator(auth_env, client, role=role)
        assert (await client.get(ROOT)).status_code == 403
        assert (await change(client, uuid.uuid4())).status_code == 403
        assert (await client.get(f"{ROOT}/{uuid.uuid4()}/events")).status_code == 403


async def test_management_excludes_all_staff_and_mixed_founder_accounts(auth_env):
    async with auth_env.client() as admin, auth_env.client() as tenant:
        await administrator(auth_env, admin, role="privileged_administrator")
        await provision(auth_env, email="founder@example.com", role="founder_private")
        payload = await register(tenant)
        assert (await login(tenant, payload)).status_code == 200
        ordinary_id = (await tenant.get("/api/v1/auth/me")).json()["id"]
        async with auth_env.engine.begin() as connection:
            founder_id = await connection.scalar(
                select(User.id).where(User.email == "founder@example.com")
            )
            await connection.execute(
                UserRole.__table__.insert().values(user_id=founder_id, role="tenant")
            )
        rows = (await admin.get(ROOT)).json()["items"]
        assert [item["id"] for item in rows] == [ordinary_id]
        assert set(rows[0]) == {
            "id",
            "full_name",
            "email",
            "status",
            "version",
            "closure_requested_at",
        }
        for target in (founder_id, uuid.uuid4(), (await admin.get("/api/v1/auth/me")).json()["id"]):
            assert (await change(admin, target)).status_code == 404
            assert (await admin.get(f"{ROOT}/{target}/events")).status_code == 404
        # MFA is rechecked for every management operation, including list reads.
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(AuthSession).values(mfa_authenticated_at=None))
        assert (await admin.get(ROOT)).status_code == 401


async def test_closed_account_request_is_visible_but_cannot_be_reactivated(auth_env):
    async with auth_env.client() as admin, auth_env.client() as tenant:
        await administrator(auth_env, admin)
        payload = await register(tenant)
        assert (await login(tenant, payload)).status_code == 200
        user_id = (await tenant.get("/api/v1/auth/me")).json()["id"]
        assert (
            await post(tenant, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 202
        row = (await admin.get(ROOT)).json()["items"][0]
        assert row["status"] == "closed" and row["closure_requested_at"] is not None
        assert (await change(admin, user_id, "active", 1)).status_code == 409
        assert (await change(admin, user_id, "suspended", 1)).status_code == 409


async def test_concurrent_admin_changes_have_one_winner_and_one_event(auth_env):
    async with auth_env.client() as first, auth_env.client() as second, auth_env.client() as tenant:
        await administrator(auth_env, first, email="admin1@example.com")
        await administrator(auth_env, second, email="admin2@example.com")
        payload = await register(tenant)
        assert (await login(tenant, payload)).status_code == 200
        user_id = (await tenant.get("/api/v1/auth/me")).json()["id"]
        tokens = await asyncio.gather(csrf(first), csrf(second))
        responses = await asyncio.wait_for(
            asyncio.gather(
                *[
                    client.post(
                        f"{ROOT}/{user_id}/status",
                        json={
                            "status": "suspended",
                            "expected_version": 0,
                            "reason": "policy_review",
                        },
                        headers={"X-CSRF-Token": token},
                    )
                    for client, token in zip((first, second), tokens, strict=True)
                ]
            ),
            timeout=30,
        )
        assert sorted(result.status_code for result in responses) == [200, 409]
        assert (await change(first, user_id, "active", 0)).status_code == 409
        assert len((await first.get(f"{ROOT}/{user_id}/events")).json()["items"]) == 1


async def test_simultaneous_closure_requests_have_one_transactional_winner(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await register(first)
        assert (await login(first, payload)).status_code == 200
        assert (await login(second, payload)).status_code == 200
        tokens = await asyncio.gather(csrf(first), csrf(second))
        responses = await asyncio.wait_for(
            asyncio.gather(
                *[
                    client.post(
                        "/api/v1/auth/closure-request",
                        json={"password": PASSWORD, "confirmation": "CLOSE"},
                        headers={"X-CSRF-Token": token},
                    )
                    for client, token in zip((first, second), tokens, strict=True)
                ]
            ),
            timeout=30,
        )
        assert sorted(result.status_code for result in responses) == [202, 403]
        async with auth_env.engine.connect() as connection:
            assert (
                await connection.scalar(select(func.count()).select_from(AccountClosureRequest))
                == 1
            )
            assert (
                await connection.scalar(select(func.count()).select_from(AccountLifecycleEvent))
                == 1
            )


async def test_staff_cannot_request_closure_and_confirmation_and_fields_are_strict(auth_env):
    async with auth_env.client() as staff, auth_env.client() as tenant:
        await administrator(auth_env, staff)
        body = {"password": PASSWORD, "confirmation": "CLOSE"}
        assert (await post(staff, "closure-request", body)).status_code == 403
        payload = await register(tenant)
        assert (await login(tenant, payload)).status_code == 200
        for extra in (
            {"user_id": str(uuid.uuid4())},
            {"status": "closed"},
            {"confirmation": "close"},
        ):
            assert (await post(tenant, "closure-request", {**body, **extra})).status_code == 422
        assert (await tenant.get("/api/v1/auth/me")).status_code == 200


async def test_lifecycle_csrf_origin_validation_pagination_and_no_private_html_contract(auth_env):
    async with auth_env.client() as admin, auth_env.client() as tenant:
        assert (await admin.get(ROOT)).status_code == 401
        await administrator(auth_env, admin)
        payload = await register(tenant)
        assert (await login(tenant, payload)).status_code == 200
        user_id = (await tenant.get("/api/v1/auth/me")).json()["id"]
        body = {"status": "suspended", "expected_version": 0, "reason": "security_review"}
        assert (await admin.post(f"{ROOT}/{user_id}/status", json=body)).status_code == 403
        token = await csrf(admin)
        assert (
            await admin.post(
                f"{ROOT}/{user_id}/status",
                json=body,
                headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"},
            )
        ).status_code == 403
        assert (await change(admin, user_id, role="administrator")).status_code == 422
        assert (await change(admin, user_id, reason="Private free text")).status_code == 422
        assert (await change(admin, user_id, version=True)).status_code == 422
        assert (await admin.get(ROOT, params={"page_size": 101})).status_code == 422
        assert (await admin.get(f"{ROOT}/{user_id}/events", params={"page": 0})).status_code == 422
        response = await admin.get(ROOT, params={"page_size": 1})
        assert (
            response.json()["has_more"] is False and "no-store" in response.headers["cache-control"]
        )
        assert (await change(admin, user_id, "active", 0)).status_code == 409


async def test_closure_password_quota_is_durable_across_app_instances(auth_env):
    async with auth_env.client(auth_closure_account_limit=1) as first:
        payload = await register(first)
        assert (await login(first, payload)).status_code == 200
        assert (
            await post(first, "closure-request", {"password": "Wrong", "confirmation": "CLOSE"})
        ).status_code == 400
        cookies = dict(first.cookies)
    async with auth_env.client(auth_closure_account_limit=1) as second:
        second.cookies.update(cookies)
        response = await post(
            second, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
        )
        assert response.status_code == 429 and "retry-after" in response.headers
        assert (await second.get("/api/v1/auth/me")).status_code == 200


async def test_f06_migration_roundtrip_drift_preserves_closed_access(auth_env):
    async with auth_env.client() as tenant:
        payload = await register(tenant)
        assert (await login(tenant, payload)).status_code == 200
        assert (
            await post(tenant, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 202
    await migrate(auth_env.database_url, "downgrade", "0005_staff_mfa")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.client() as tenant:
        assert (await login(tenant, payload)).status_code == 401


async def test_closure_and_admin_mutations_work_with_a_single_database_connection(
    auth_env, monkeypatch
):
    def single_connection(settings):
        return create_async_engine(
            settings.database_url.get_secret_value(), pool_size=1, max_overflow=0, pool_timeout=0.2
        )

    monkeypatch.setattr("app.main.create_database_engine", single_connection)
    async with auth_env.client() as admin, auth_env.client() as tenant:
        await administrator(auth_env, admin)
        payload = await register(tenant)
        assert (await login(tenant, payload)).status_code == 200
        user_id = (await tenant.get("/api/v1/auth/me")).json()["id"]
        assert (await change(admin, user_id)).status_code == 200
        assert (await change(admin, user_id, "active", 1)).status_code == 200
        assert (await login(tenant, payload)).status_code == 200
        assert (
            await post(tenant, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 202


async def test_closure_and_suspension_roll_back_on_database_failure(auth_env, monkeypatch):
    async def unavailable(*args):
        raise SQLAlchemyError("synthetic failure")

    async with auth_env.client() as admin, auth_env.client() as tenant:
        await administrator(auth_env, admin)
        payload = await register(tenant)
        assert (await login(tenant, payload)).status_code == 200
        user_id = (await tenant.get("/api/v1/auth/me")).json()["id"]
        monkeypatch.setattr("app.api.lifecycle.revoke_account_credentials", unavailable)
        assert (await change(admin, user_id)).status_code == 503
        assert (
            await post(tenant, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 503
        assert (await tenant.get("/api/v1/auth/me")).status_code == 200
        async with auth_env.engine.connect() as connection:
            row = (
                await connection.execute(
                    select(User.status, User.lifecycle_version).where(User.id == uuid.UUID(user_id))
                )
            ).one()
            assert row.status == "active" and row.lifecycle_version == 0
            assert (
                await connection.scalar(select(func.count()).select_from(AccountClosureRequest))
                == 0
            )
            assert (
                await connection.scalar(select(func.count()).select_from(AccountLifecycleEvent))
                == 0
            )


async def test_login_racing_suspension_cannot_leave_a_live_session(auth_env):
    async with auth_env.client() as admin, auth_env.client() as tenant:
        await administrator(auth_env, admin)
        payload = await register(tenant)
        async with auth_env.engine.connect() as connection:
            user_id = await connection.scalar(select(User.id).where(User.email == payload["email"]))
        admin_token, tenant_token = await asyncio.gather(csrf(admin), csrf(tenant))
        results = await asyncio.wait_for(
            asyncio.gather(
                admin.post(
                    f"{ROOT}/{user_id}/status",
                    json={
                        "status": "suspended",
                        "expected_version": 0,
                        "reason": "security_review",
                    },
                    headers={"X-CSRF-Token": admin_token},
                ),
                tenant.post(
                    "/api/v1/auth/login",
                    json={"email": payload["email"], "password": PASSWORD},
                    headers={"X-CSRF-Token": tenant_token},
                ),
            ),
            timeout=30,
        )
        assert results[0].status_code == 200 and results[1].status_code in (200, 401)
        assert (await tenant.get("/api/v1/auth/me")).status_code == 401
        await assert_revoked(auth_env, user_id)


async def test_administrator_mutation_limit_is_durable_even_for_failed_transitions(auth_env):
    async with auth_env.client(auth_admin_mutation_limit=1) as admin, auth_env.client() as tenant:
        await administrator(auth_env, admin)
        payload = await register(tenant)
        async with auth_env.engine.connect() as connection:
            user_id = await connection.scalar(select(User.id).where(User.email == payload["email"]))
        assert (await change(admin, user_id, "active", 0)).status_code == 409
        cookies = dict(admin.cookies)
    async with auth_env.client(auth_admin_mutation_limit=1) as admin:
        admin.cookies.update(cookies)
        result = await change(admin, user_id)
        assert result.status_code == 429 and "retry-after" in result.headers
