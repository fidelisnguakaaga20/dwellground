import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest
from sqlalchemy import func, select, update

from app.core.permissions import permissions_for
from app.models.auth import User
from app.models.enquiry import ContactReveal, EnquiryMessage, ListingEnquiry
from app.services import enquiry as enquiry_service
from app.services import publication as publication_service
from tests.auth import test_publication
from tests.auth.support import csrf, post
from tests.auth.test_area_work import tenant_session
from tests.auth.test_listing_details import save_details
from tests.auth.test_publication import availability, decide, options, passed_without_outcome
from tests.auth.test_publication import prepare as prepare_listing
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/enquiries"
QUESTION = "Is the water supply steady during the dry season?"
OWNER_PHONE = "+2348000000101"


async def tenant(auth_env, client, email="tenant@example.com", phone="+2348000000202"):
    await tenant_session(auth_env, client, email)
    if phone:
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(User)
                .where(User.email == email)
                .values(phone_verified_at=datetime.now(UTC), verified_phone=phone)
            )
    return client


async def published(auth_env, owner, admin, verifier, monkeypatch, share=True):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    if share:
        # The owner opts into phone and WhatsApp through the normal details form.
        monkeypatch.setattr(
            test_publication,
            "save_details",
            partial(save_details, share_phone=True, share_whatsapp=True),
        )
    parent = await prepare_listing(auth_env, owner, admin, verifier)
    assert (await decide(admin, parent)).status_code == 200
    return parent


async def ask(client, parent, body=QUESTION, request_id=None):
    return await post(
        client,
        "enquiries",
        {"request_id": request_id or str(uuid.uuid4()), "property_id": parent, "body": body},
    )


async def reply(client, item, body, count, request_id=None):
    return await post(
        client,
        f"enquiries/{item}/messages",
        {
            "request_id": request_id or str(uuid.uuid4()),
            "expected_message_count": count,
            "body": body,
        },
    )


async def reveal(client, parent, channel="phone"):
    token = await csrf(client)
    return await client.post(
        f"/api/v1/listings/{parent}/contact",
        json={"channel": channel},
        headers={"X-CSRF-Token": token},
    )


async def test_enquiry_thread_keeps_contacts_private_and_closes(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as other,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            await tenant(auth_env, other, "other@example.com", "+2348000000303")
            assert (await guest.get(ROOT)).status_code == 401
            assert (await ask(guest, parent)).status_code == 401
            assert (await ask(admin, parent)).status_code == 403
            for text in (
                "Call me on 0803 123 4567 please",
                "Email me at renter@example.com",
                "See https://example.com",
                "x",
            ):
                assert (await ask(renter, parent, text)).status_code == 422, text
            request_id = str(uuid.uuid4())
            started = await ask(renter, parent, request_id=request_id)
            assert started.status_code == 200, started.json()
            item = started.json()
            assert item["counterpart"] == "Owner" and item["listing_label"] is None
            assert item["role"] == "tenant" and item["unread"] == 0
            # A lost response retried with the same request id returns the same enquiry.
            again = await ask(renter, parent, request_id=request_id)
            assert again.json()["id"] == item["id"]
            assert (await ask(renter, parent)).status_code == 409  # one open per listing
            for value in ("tenant@example.com", "+2348000000202", "owner@example.com", OWNER_PHONE):
                assert value not in started.text
            inbox = (await owner.get(ROOT)).json()
            assert inbox["unread"] == 1
            [summary] = inbox["items"]
            assert summary["role"] == "owner" and summary["counterpart"] == "Synthetic"
            assert "tenant@example.com" not in (await owner.get(f"{ROOT}/{item['id']}")).text
            # Others cannot see or write to the thread; it looks like an unknown enquiry.
            assert (await other.get(f"{ROOT}/{item['id']}")).status_code == 404
            assert (await reply(other, item["id"], "Hello there", 1)).status_code == 404
            assert (await other.get(f"{ROOT}/{uuid.uuid4()}")).status_code == 404
            assert (
                await reply(owner, item["id"], "Yes, there is a borehole.", 2)
            ).status_code == 409
            answered = await reply(owner, item["id"], "Yes, there is a borehole.", 1)
            assert answered.status_code == 200 and answered.json()["message_count"] == 2
            assert (await reply(owner, item["id"], "Call 08031234567", 2)).status_code == 422
            assert (await renter.get(ROOT)).json()["unread"] == 1
            seen = await post(renter, f"enquiries/{item['id']}/read", {"seen": 2})
            assert seen.json()["unread"] == 0
            thread = (await renter.get(f"{ROOT}/{item['id']}")).json()
            assert [m["author"] for m in thread["messages"]] == ["tenant", "owner"]
            closed = await post(owner, f"enquiries/{item['id']}/close", {"expected_version": 2})
            assert closed.json()["state"] == "closed"
            assert (await reply(renter, item["id"], "One more thing", 2)).status_code == 409
            # Closed enquiries stay readable, and a new one can be started.
            assert (await ask(renter, parent)).status_code == 200
            assert "no-store" in (await renter.get(ROOT)).headers["cache-control"]


async def test_questions_need_email_but_numbers_and_viewings_need_a_phone(auth_env, monkeypatch):
    # Decision 214: the phone rule applies while real texts can be sent; keep it on here.
    from app.services import phone_rule
    from tests.auth.test_viewing import request as request_viewing

    monkeypatch.setattr(phone_rule, "configure", lambda settings: None)
    monkeypatch.setattr(phone_rule, "_required", True)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as unconfirmed,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, unconfirmed, "plain@example.com", phone=None)
            # SRS-A-005: a confirmed email is enough to ask a question; the owner's number
            # and a viewing still need a confirmed phone.
            assert (await ask(unconfirmed, parent)).status_code == 200
            refused = await reveal(unconfirmed, parent)
            assert refused.status_code == 403 and "phone" in refused.json()["detail"]
            assert (await request_viewing(unconfirmed, parent)).status_code == 403
            await tenant(auth_env, renter)
            # The owner cannot enquire about their own listing.
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(User)
                    .where(User.email == "owner@example.com")
                    .values(email_verified_at=datetime.now(UTC))
                )
            assert (await ask(owner, parent)).status_code == 409
            assert (await ask(renter, str(uuid.uuid4()))).status_code == 404
            assert (await availability(owner, parent, "rented")).status_code == 200
            response = await ask(renter, parent)
            assert response.status_code == 404
            assert response.json() == {"detail": "Listing not found."}
            assert (await reveal(renter, parent)).status_code == 404


async def test_usually_replies_within_a_day_shows_only_when_earned(auth_env, monkeypatch):
    # Decision 243: at least 3 questions in 90 days and at least 80% answered within a day.
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)

            async def label():
                listing = await guest.get(f"/api/v1/listings/{parent}")
                assert listing.status_code == 200
                return listing.json()["owner_replies_quickly"]

            assert await label() is False
            items = []
            for number in range(4):
                async with auth_env.client(**options(port)) as renter:
                    await tenant(auth_env, renter, f"quick-{number}@example.com", phone=None)
                    asked = await ask(renter, parent)
                    assert asked.status_code == 200
                    items.append(asked.json()["id"])
            for item in items[:3]:
                assert (await reply(owner, item, "Yes, it is still free.", 1)).status_code == 200
            # 3 of 3 counted questions answered; the fourth is under a day old, so not counted.
            assert await label() is True
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(ListingEnquiry)
                    .where(ListingEnquiry.id == uuid.UUID(items[3]))
                    .values(created_at=datetime.now(UTC) - timedelta(days=2))
                )
            # Now 3 of 4 (75%) were answered within a day: the label goes away.
            assert await label() is False
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(ListingEnquiry)
                    .where(ListingEnquiry.id == uuid.UUID(items[3]))
                    .values(created_at=datetime.now(UTC) - timedelta(days=91))
                )
            # Questions older than 90 days no longer count.
            assert await label() is True


async def test_contact_reveal_needs_opt_in_is_logged_and_capped(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            listing = (await guest.get(f"/api/v1/listings/{parent}")).json()
            assert listing["contact_options"] == ["phone", "whatsapp"]
            assert OWNER_PHONE not in str(listing)
            assert (await reveal(guest, parent)).status_code == 401
            await tenant(auth_env, renter)
            shown = await reveal(renter, parent, "whatsapp")
            assert shown.status_code == 200
            assert shown.json() == {"channel": "whatsapp", "phone": OWNER_PHONE}
            assert "no-store" in shown.headers["cache-control"]
            assert (await reveal(renter, parent)).status_code == 200  # repeat: logged, not capped
            async with auth_env.engine.connect() as db:
                assert await db.scalar(select(func.count()).select_from(ContactReveal)) == 2
            log = (await owner.get("/api/v1/auth/contact-reveals")).json()["items"]
            assert [item["channel"] for item in log] == ["phone", "whatsapp"]
            assert all(item["tenant"] == "Synthetic" for item in log)
            assert "tenant@example.com" not in str(log) and "+2348000000202" not in str(log)
            assert (await renter.get("/api/v1/auth/contact-reveals")).json()["items"] == []
            # A repeat reveal of a listing seen in the last 24 hours never uses the allowance.
            monkeypatch.setattr(enquiry_service, "DAILY_REVEALS", 0)
            assert (await reveal(renter, parent)).status_code == 200
            # Once that is older than 24 hours, the listing counts as new and the cap applies.
            async with auth_env.engine.begin() as db:
                await db.execute(
                    ContactReveal.__table__.update().values(
                        created_at=datetime.now(UTC) - timedelta(hours=25)
                    )
                )
            capped = await reveal(renter, parent)
            assert capped.status_code == 429 and OWNER_PHONE not in capped.text


async def test_reveal_is_refused_without_opt_in(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch, share=False)
            assert (await renter.get(f"/api/v1/listings/{parent}")).json()["contact_options"] == []
            await tenant(auth_env, renter)
            refused = await reveal(renter, parent)
            assert refused.status_code == 409 and OWNER_PHONE not in refused.text
            async with auth_env.engine.connect() as db:
                assert await db.scalar(select(func.count()).select_from(ContactReveal)) == 0
            monkeypatch.setattr(enquiry_service, "DAILY_ENQUIRIES", 1)
            assert (await ask(renter, parent)).status_code == 200
            item = (await renter.get(ROOT)).json()["items"][0]
            assert (
                await post(renter, f"enquiries/{item['id']}/close", {"expected_version": 1})
            ).status_code == 200
            assert (await ask(renter, parent)).status_code == 429


async def test_concurrent_replies_keep_one_message_per_slot(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            item = (await ask(renter, parent)).json()["id"]
            results = await asyncio.gather(
                reply(owner, item, "First answer here", 1),
                reply(renter, item, "Second question here", 1),
            )
            assert sorted(result.status_code for result in results) == [200, 409]
            async with auth_env.engine.connect() as db:
                count = await db.scalar(
                    select(func.count())
                    .select_from(EnquiryMessage)
                    .where(EnquiryMessage.enquiry_id == uuid.UUID(item))
                )
                assert count == 2


async def test_enquiry_writes_are_rate_limited(auth_env):
    async with auth_env.client(enquiry_write_limit=2) as renter:
        await tenant(auth_env, renter)
        for _ in range(2):
            assert (await ask(renter, str(uuid.uuid4()))).status_code == 404
        assert (await ask(renter, str(uuid.uuid4()))).status_code == 429


def test_only_ordinary_tenants_can_ask():
    assert "enquiries:ask" in permissions_for(["tenant"])
    assert "enquiries:ask" in permissions_for(["tenant", "landlord"])
    for roles in (["landlord"], ["administrator"], ["tenant", "administrator"]):
        assert "enquiries:ask" not in permissions_for(roles)


async def test_expired_availability_blocks_new_contact(auth_env, monkeypatch):
    # SRS 17 and 41: once availability expires, new enquiries and phone reveals stop.
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            assert (await renter.get(f"/api/v1/listings/{parent}")).status_code == 200
            later = datetime.now(UTC) + timedelta(days=8)
            monkeypatch.setattr(publication_service, "now", lambda: later)
            response = await ask(renter, parent)
            assert response.status_code == 404
            assert response.json() == {"detail": "Listing not found."}
            assert (await reveal(renter, parent)).status_code == 404
            async with auth_env.engine.begin() as db:
                assert await db.scalar(select(func.count()).select_from(EnquiryMessage)) == 0
                assert await db.scalar(select(func.count()).select_from(ContactReveal)) == 0
