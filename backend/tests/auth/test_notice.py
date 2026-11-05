import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.permissions import permissions_for
from app.models.auth import User
from app.models.notice import Notice, NoticeDelivery
from app.models.viewing import Viewing
from app.services import notice as notice_service
from tests.auth.support import post
from tests.auth.test_enquiry import ask, published, reply, tenant
from tests.auth.test_lifecycle import administrator
from tests.auth.test_publication import options
from tests.auth.test_report import file, moderate, verify_owner_email
from tests.auth.test_viewing import act
from tests.auth.test_viewing import request as request_viewing
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth"


class Sink:
    """Records notices instead of writing files; can fail on demand."""

    def __init__(self, error=None):
        self.sent, self.error = [], error

    async def deliver_notice(self, recipient, text, link):
        if self.error:
            raise self.error
        self.sent.append((recipient, text, link))


def factory(auth_env):
    return async_sessionmaker(auth_env.engine, expire_on_commit=False)


async def deliveries(auth_env, user_email):
    async with auth_env.engine.connect() as db:
        return (
            await db.execute(
                select(Notice.kind, NoticeDelivery.channel, NoticeDelivery.state)
                .join(Notice, Notice.id == NoticeDelivery.notice_id)
                .join(User, User.id == Notice.user_id)
                .where(User.email == user_email)
                .order_by(NoticeDelivery.created_at, NoticeDelivery.channel)
            )
        ).all()


async def notify(auth_env, email, kind="viewing_updated", link="/account/viewings"):
    async with factory(auth_env)() as database, database.begin():
        user_id = await database.scalar(select(User.id).where(User.email == email))
        await notice_service.notify(database, user_id, kind, link)


def at(monkeypatch, moment):
    monkeypatch.setattr(notice_service, "utc_now", lambda: moment)


async def test_events_create_private_collapsed_notices(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch, share=False)
            await tenant(auth_env, renter)
            await verify_owner_email(auth_env)
            assert (await guest.get(f"{ROOT}/notices")).status_code == 401
            enquiry = (await ask(renter, parent)).json()["id"]
            inbox = (await owner.get(f"{ROOT}/notices")).json()
            assert inbox["unread"] == 1
            [item] = inbox["items"]
            assert item["kind"] == "enquiry_message" and item["read"] is False
            assert item["link"] == f"/account/enquiries/{enquiry}"
            # Notices hold a fixed sentence and a link only: no names, text or contact values.
            text = (await owner.get(f"{ROOT}/notices")).text
            for value in ("water supply", "Synthetic", "tenant@example.com", "+2348000000202"):
                assert value not in text
            # Repeat messages collapse behind the unread notice.
            assert (await reply(renter, enquiry, "Also, is there parking?", 1)).status_code == 200
            assert (await owner.get(f"{ROOT}/notices")).json()["unread"] == 1
            assert (await reply(owner, enquiry, "Yes, two spaces.", 2)).status_code == 200
            [for_renter] = (await renter.get(f"{ROOT}/notices")).json()["items"]
            assert for_renter["kind"] == "enquiry_message"
            # Someone else's notice cannot be used as an anchor.
            foreign = await post(owner, "notices/read", {"up_to": for_renter["id"]})
            assert foreign.status_code == 404
            read = await post(owner, "notices/read", {"up_to": item["id"]})
            assert read.status_code == 200 and read.json()["unread"] == 0
            assert (await reply(renter, enquiry, "Thank you.", 3)).status_code == 200
            assert (await owner.get(f"{ROOT}/notices")).json()["unread"] == 1
            # Email is on by default; SMS stays off until chosen.
            owner_rows = await deliveries(auth_env, "owner@example.com")
            assert owner_rows == [("enquiry_message", "email", "pending")] * 2
            viewing = (await request_viewing(renter, parent)).json()
            kinds = [n["kind"] for n in (await owner.get(f"{ROOT}/notices")).json()["items"]]
            assert kinds[0] == "viewing_requested"
            assert (await act(owner, viewing["id"], "confirm", 1)).status_code == 200
            latest = (await renter.get(f"{ROOT}/notices")).json()["items"][0]
            assert latest["kind"] == "viewing_updated"
            assert latest["link"] == f"/account/viewings/{viewing['id']}"
            # One reminder per confirmed time for each side, however often the worker runs.
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(Viewing)
                    .where(Viewing.id == uuid.UUID(viewing["id"]))
                    .values(starts_at=datetime.now(UTC) + timedelta(hours=3))
                )
            assert await notice_service.queue_reminders(factory(auth_env)) == 2
            await notice_service.queue_reminders(factory(auth_env))
            async with auth_env.engine.connect() as db:
                reminders = await db.scalar(
                    select(func.count())
                    .select_from(Notice)
                    .where(Notice.kind == "viewing_reminder")
                )
                assert reminders == 2


async def test_worker_sends_retries_and_ignores_stale_leases(auth_env, monkeypatch):
    async with auth_env.client() as renter, auth_env.client() as admin:
        await tenant(auth_env, renter)
        await administrator(auth_env, admin)
        assert (await renter.get(f"{ROOT}/notice-deliveries")).status_code == 403
        saved = await post(
            renter, "notice-settings", {"email": True, "sms": True, "expected_version": 0}
        )
        assert saved.status_code == 200 and saved.json()["sms"] is True
        await notify(auth_env, "tenant@example.com")
        mail, sms = Sink(), Sink(ValueError("not a synthetic number"))
        assert await notice_service.deliver_due(factory(auth_env), mail, sms) == 2
        [(recipient, text, link)] = mail.sent
        assert recipient == "tenant@example.com" and link == "/account/viewings"
        assert text == notice_service.TEXT["viewing_updated"]
        assert await deliveries(auth_env, "tenant@example.com") == [
            ("viewing_updated", "email", "sent"),
            ("viewing_updated", "sms", "failed"),
        ]
        # A failing sink is retried with growing gaps, then marked failed.
        await post(renter, "notice-settings", {"email": True, "sms": False, "expected_version": 1})
        await notify(auth_env, "tenant@example.com", "report_closed", "/account/reports")
        broken = Sink(RuntimeError("sink down"))
        moment = datetime.now(UTC)
        for _ in range(notice_service.MAX_ATTEMPTS):
            at(monkeypatch, moment)
            assert await notice_service.deliver_due(factory(auth_env), broken, sms) == 1
            moment += timedelta(hours=2)
        at(monkeypatch, moment)
        assert await notice_service.deliver_due(factory(auth_env), broken, sms) == 0
        failed = (await admin.get(f"{ROOT}/notice-deliveries")).json()
        assert failed["failed"] == 2
        [stuck] = [item for item in failed["items"] if item["kind"] == "report_closed"]
        assert stuck["attempts"] == 5 and stuck["last_error"] == "sink_failed"
        assert stuck["can_retry"] is True and stuck["account_name"] == "Synthetic"
        assert "tenant@example.com" not in str(failed)
        [unsupported] = [item for item in failed["items"] if item["channel"] == "sms"]
        assert unsupported["last_error"] == "recipient_unsupported"
        retried = await post(
            admin, f"notice-deliveries/{stuck['id']}/retry", {"expected_manual_retries": 0}
        )
        assert retried.status_code == 200
        stale = await post(
            admin, f"notice-deliveries/{stuck['id']}/retry", {"expected_manual_retries": 0}
        )
        assert stale.status_code == 409
        # A worker whose lease ran out cannot overwrite the worker that took over.
        first, second = uuid.uuid4(), uuid.uuid4()
        [(delivery_id, _, channel)] = await notice_service.claim(factory(auth_env), first, 10)
        assert delivery_id == uuid.UUID(stuck["id"]) and channel == "email"
        at(monkeypatch, moment + notice_service.LEASE + timedelta(seconds=1))
        [(again, _, _)] = await notice_service.claim(factory(auth_env), second, 10)
        assert again == delivery_id
        assert not await notice_service.record(factory(auth_env), delivery_id, first, "sent", None)
        assert await notice_service.record(factory(auth_env), delivery_id, second, "sent", None)


async def test_settings_cancel_optional_notices_but_not_required_ones(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as plain,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch, share=False)
            await tenant(auth_env, renter)
            await tenant(auth_env, plain, "plain@example.com", phone=None)
            await verify_owner_email(auth_env)
            settings = (await plain.get(f"{ROOT}/notice-settings")).json()
            assert settings == {
                "email": True,
                "sms": False,
                "email_available": True,
                "sms_available": False,
                "version": 0,
            }
            no_phone = await post(
                plain, "notice-settings", {"email": True, "sms": True, "expected_version": 0}
            )
            assert no_phone.status_code == 422
            off = await post(
                owner, "notice-settings", {"email": False, "sms": False, "expected_version": 0}
            )
            assert off.status_code == 200
            stale = await post(
                owner, "notice-settings", {"email": True, "sms": False, "expected_version": 0}
            )
            assert stale.status_code == 409
            # With email off, an ordinary notice queues no email; a suspension still does.
            await ask(renter, parent)
            report = (await file(renter, "listing", parent)).json()
            assert (await moderate(admin, report["id"], "claim", 1)).status_code == 200
            suspended = await moderate(
                admin, report["id"], "suspend-listing", 2, reason="report_under_review"
            )
            assert suspended.status_code == 200
            assert (
                await moderate(admin, report["id"], "resolve", 3, resolution="action_taken")
            ).status_code == 200
            assert await deliveries(auth_env, "owner@example.com") == [
                ("listing_suspended", "email", "pending")
            ]
            [closed] = (await renter.get(f"{ROOT}/notices")).json()["items"][:1]
            assert closed["kind"] == "report_closed" and closed["link"] == "/account/reports"
            owner_kinds = {n["kind"] for n in (await owner.get(f"{ROOT}/notices")).json()["items"]}
            assert owner_kinds == {"enquiry_message", "listing_suspended"}
            # A delivery queued before the person switched the channel off is cancelled.
            await post(
                renter, "notice-settings", {"email": False, "sms": False, "expected_version": 0}
            )
            mail = Sink()
            await notice_service.deliver_due(factory(auth_env), mail, Sink())
            assert [row[2] for row in await deliveries(auth_env, "tenant@example.com")] == [
                "cancelled"
            ]
            assert [entry[0] for entry in mail.sent] == ["owner@example.com"]


def test_only_sole_administrators_operate_deliveries():
    assert "notifications:operate" in permissions_for(["administrator"])
    for roles in (["tenant"], ["landlord"], ["privileged_administrator"], ["property_verifier"]):
        assert "notifications:operate" not in permissions_for(roles)
