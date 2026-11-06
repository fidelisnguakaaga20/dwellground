import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.auth import (
    AccountClosureRequest,
    AccountLifecycleEvent,
    AuthAuditLog,
    AuthSession,
    User,
)
from app.models.enquiry import EnquiryMessage
from app.models.notice import Notice
from app.services import retention
from tests.auth.support import PASSWORD, login, post, register
from tests.auth.test_enquiry import ask, published, reply, tenant
from tests.auth.test_publication import options
from tests.auth.test_report import file, verify_owner_email
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
RENTER = "tenant@example.com"
RENTER_PHONE = "+2348000000202"
OWNER_REPLY = "Yes, there is a borehole."


def factory(auth_env):
    return async_sessionmaker(auth_env.engine, expire_on_commit=False)


async def close(client):
    result = await post(client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
    assert result.status_code == 202
    return result


async def age_closure(auth_env, email, days):
    async with auth_env.engine.begin() as db:
        user_id = await db.scalar(select(User.id).where(User.email == email))
        await db.execute(
            update(AccountClosureRequest)
            .where(AccountClosureRequest.user_id == user_id)
            .values(created_at=datetime.now(UTC) - timedelta(days=days))
        )
    return user_id


async def conversation(auth_env, monkeypatch, owner, admin, verifier, renter):
    parent = await published(auth_env, owner, admin, verifier, monkeypatch)
    await tenant(auth_env, renter)
    await verify_owner_email(auth_env)
    item = (await ask(renter, parent)).json()
    assert (await reply(owner, item["id"], OWNER_REPLY, 1)).status_code == 200
    return parent, item


async def test_retention_schedule_is_public_and_labelled_proposed(auth_env):
    async with auth_env.client() as guest:
        result = await guest.get("/api/v1/privacy/retention")
        assert result.status_code == 200
        body = result.json()
        assert body["status"] == "proposed"
        categories = [item["category"] for item in body["items"]]
        assert categories == [key for key, *_ in retention.SCHEDULE]
        assert {"drafts", "evidence", "security", "closed"} <= set(categories)


async def test_download_contains_own_data_but_never_reports_about_you(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as guest,
        ):
            _, item = await conversation(auth_env, monkeypatch, owner, admin, verifier, renter)
            # The owner reports the renter; the renter must never learn of it.
            filed = await file(owner, "enquiry", item["id"], "abusive_conduct", "Secret note")
            assert filed.status_code == 200
            assert (await post(guest, "privacy/export", {"password": PASSWORD})).status_code in (
                401,
                403,
            )
            wrong = await post(renter, "privacy/export", {"password": "Wrong password"})
            assert wrong.status_code == 400
            result = await post(renter, "privacy/export", {"password": PASSWORD})
            assert result.status_code == 200
            assert "attachment" in result.headers["content-disposition"]
            assert "no-store" in result.headers["cache-control"]
            data = result.json()
            assert data["account"]["email"] == RENTER
            assert data["account"]["verified_phone"] == RENTER_PHONE
            [thread] = data["enquiries"]
            assert thread["your_side"] == "tenant"
            assert [m["from"] for m in thread["messages"]] == ["you", "the other person"]
            assert data["reports_you_made"] == []
            assert any(entry["action"] == "login" for entry in data["sign_in_history"])
            text = json.dumps(data)
            for hidden in ("owner@example.com", "+2348000000101", "Secret note", "password"):
                assert hidden not in text, hidden
            # The owner's own download lists the report they made, with their note.
            mine = (await post(owner, "privacy/export", {"password": PASSWORD})).json()
            assert [r["note"] for r in mine["reports_you_made"]] == ["Secret note"]
            assert mine["properties"][0]["private_address"]
            async with auth_env.engine.connect() as db:
                exported = await db.scalar(
                    select(func.count())
                    .select_from(AuthAuditLog)
                    .where(AuthAuditLog.action == "data_exported")
                )
                assert exported == 2
            # Three attempts per hour per account, including the wrong password above.
            assert (await post(renter, "privacy/export", {"password": PASSWORD})).status_code == 200
            assert (await post(renter, "privacy/export", {"password": PASSWORD})).status_code == 429


async def test_closed_account_can_be_reopened_within_thirty_days(auth_env):
    async with auth_env.client() as person, auth_env.client() as later:
        payload = await register(person, "closer@example.com")
        assert (await login(person, payload)).status_code == 200
        await close(person)
        credentials = {"email": payload["email"], "password": payload["password"]}
        wrong = await post(later, "closure-reopen", {**credentials, "password": "Not it"})
        unknown = await post(
            later, "closure-reopen", {**credentials, "email": "nobody@example.com"}
        )
        assert wrong.status_code == unknown.status_code == 400
        assert wrong.json() == unknown.json()
        reopened = await post(later, "closure-reopen", credentials)
        assert reopened.status_code == 200, reopened.text
        assert "open again" in reopened.json()["message"]
        assert (await post(later, "closure-reopen", credentials)).status_code == 400
        assert (await login(later, payload)).status_code == 200
        # It can be closed again; after 30 days it can no longer be reopened.
        await close(later)
        await age_closure(auth_env, payload["email"], 31)
    async with auth_env.client() as late:
        assert (await post(late, "closure-reopen", credentials)).status_code == 400
        async with auth_env.engine.connect() as db:
            actions = (
                await db.scalars(
                    select(AccountLifecycleEvent.action).order_by(AccountLifecycleEvent.version)
                )
            ).all()
            assert actions == ["closure_requested", "closure_cancelled", "closure_requested"]


async def test_retention_job_anonymises_after_grace_and_is_idempotent(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            _, item = await conversation(auth_env, monkeypatch, owner, admin, verifier, renter)
            await close(renter)
            # Inside the grace period nothing changes.
            assert await retention.anonymise_due(factory(auth_env)) == 0
            user_id = await age_closure(auth_env, RENTER, 31)
            assert await retention.anonymise_due(factory(auth_env)) == 1
            assert await retention.anonymise_due(factory(auth_env)) == 0
            async with auth_env.engine.connect() as db:
                user = (await db.execute(select(User).where(User.id == user_id))).one()
                assert user.full_name == "Closed account"
                assert user.email.endswith("@closed.invalid") and user.verified_phone is None
                bodies = (
                    await db.scalars(
                        select(EnquiryMessage.body)
                        .where(EnquiryMessage.enquiry_id == uuid.UUID(item["id"]))
                        .order_by(EnquiryMessage.sequence)
                    )
                ).all()
                assert bodies == [retention.REMOVED_MESSAGE, OWNER_REPLY]
                for model in (Notice, AuthSession):
                    left = await db.scalar(
                        select(func.count()).select_from(model).where(model.user_id == user_id)
                    )
                    assert left == 0, model.__name__
                closure = await db.scalar(
                    select(AccountClosureRequest.anonymised_at).where(
                        AccountClosureRequest.user_id == user_id
                    )
                )
                assert closure is not None
            # The owner keeps the enquiry, without the renter's words or name.
            thread = (await owner.get(f"/api/v1/auth/enquiries/{item['id']}")).json()
            assert RENTER not in json.dumps(thread)
    async with auth_env.client() as late:
        credentials = {"email": RENTER, "password": PASSWORD}
        assert (await post(late, "closure-reopen", credentials)).status_code == 400
        assert (await login(late, credentials)).status_code == 401


async def test_sign_in_logs_older_than_twelve_months_are_deleted(auth_env):
    async with auth_env.client() as person:
        payload = await register(person, "logs@example.com")
        assert (await login(person, payload)).status_code == 200
    moment = datetime.now(UTC)
    async with auth_env.engine.begin() as db:
        user_id = await db.scalar(select(User.id).where(User.email == payload["email"]))
        await db.execute(
            insert(AuthAuditLog),
            [
                {"user_id": user_id, "action": "login", "created_at": moment - timedelta(days=400)},
                {"user_id": user_id, "action": "login", "created_at": moment - timedelta(days=300)},
            ],
        )
    assert await retention.prune_auth_logs(factory(auth_env)) == 1
    assert await retention.prune_auth_logs(factory(auth_env)) == 0
    async with auth_env.engine.connect() as db:
        oldest = await db.scalar(
            select(func.min(AuthAuditLog.created_at)).where(AuthAuditLog.user_id == user_id)
        )
        assert oldest > moment - timedelta(days=365)
