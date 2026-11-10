import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.permissions import permissions_for
from app.models.viewing import Viewing, ViewingAddressReveal, ViewingEvent
from app.services import publication as publication_service
from app.services import viewing as viewing_service
from tests.auth import test_publication
from tests.auth.support import csrf, post
from tests.auth.test_enquiry import OWNER_PHONE, published, tenant
from tests.auth.test_listing_details import save_details
from tests.auth.test_property import create
from tests.auth.test_publication import options
from tests.auth.test_review import FIELDS
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/viewings"
LAGOS = viewing_service.LAGOS


def slot(days=2, hour=10, minute=0):
    day = datetime.now(LAGOS).date() + timedelta(days=days)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=LAGOS)


async def request(client, parent, when=None, request_id=None):
    return await post(
        client,
        "viewings",
        {
            "request_id": request_id or str(uuid.uuid4()),
            "property_id": parent,
            "starts_at": (when or slot()).isoformat(),
        },
    )


async def act(client, item, action, version, **extra):
    return await post(client, f"viewings/{item}/{action}", {"expected_version": version, **extra})


async def address(client, item):
    token = await csrf(client)
    return await client.post(f"{ROOT}/{item}/address", json={}, headers={"X-CSRF-Token": token})


async def publish_sharing_address(auth_env, owner, admin, verifier, monkeypatch, share=True):
    # The owner opts into address sharing for viewings through the normal details form.
    if share:
        original = test_publication.save_details

        async def sharing(client, parent, view=None, **changes):
            return await original(client, parent, view, share_viewing_address=True, **changes)

        monkeypatch.setattr(test_publication, "save_details", sharing)
    else:
        monkeypatch.setattr(test_publication, "save_details", save_details)
    return await published(auth_env, owner, admin, verifier, monkeypatch, share=False)


def clock(monkeypatch, moment):
    monkeypatch.setattr(viewing_service, "utc_now", lambda: moment)


async def test_viewing_lifecycle_releases_address_only_when_confirmed(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as other,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await publish_sharing_address(auth_env, owner, admin, verifier, monkeypatch)
            listing = (await guest.get(f"/api/v1/listings/{parent}")).json()
            assert listing["viewing_address_shared"] is True
            assert FIELDS["private_address"] not in str(listing)
            await tenant(auth_env, renter)
            await tenant(auth_env, other, "other@example.com", "+2348000000303")
            assert (await guest.get(ROOT)).status_code == 401
            assert (await request(guest, parent)).status_code == 401
            assert (await request(admin, parent)).status_code == 403
            assert (await request(owner, parent)).status_code == 409  # their own listing
            now = datetime.now(LAGOS)
            for when in (
                slot(hour=10, minute=10),  # not on the quarter hour
                slot(hour=7, minute=45),  # before daylight hours
                slot(hour=17, minute=15),  # after daylight hours
                now + timedelta(hours=2),  # too soon
                slot(days=31),  # too far ahead
            ):
                assert (await request(renter, parent, when)).status_code == 422, when
            naive = await post(
                renter,
                "viewings",
                {
                    "request_id": str(uuid.uuid4()),
                    "property_id": parent,
                    "starts_at": slot().replace(tzinfo=None).isoformat(),
                },
            )
            assert naive.status_code == 422
            request_id = str(uuid.uuid4())
            started = await request(renter, parent, request_id=request_id)
            assert started.status_code == 200, started.json()
            item = started.json()
            assert item["state"] == "requested" and item["counterpart"] == "Owner"
            assert item["listing_label"] is None and item["address_shared"] is True
            assert item["address_available"] is False and item["needs_response"] is False
            assert item["actions"] == ["propose", "cancel"]
            # A lost response retried with the same request id returns the same viewing.
            assert (await request(renter, parent, request_id=request_id)).json()["id"] == item["id"]
            assert (await request(renter, parent)).status_code == 409  # one active per listing
            for value in ("tenant@example.com", "+2348000000202", "owner@example.com", OWNER_PHONE):
                assert value not in started.text
            inbox = (await owner.get(ROOT)).json()
            assert inbox["needs_response"] == 1
            [summary] = inbox["items"]
            assert summary["counterpart"] == "Synthetic" and summary["role"] == "owner"
            assert summary["actions"] == ["confirm", "propose", "decline", "cancel"]
            # The address stays private before confirmation and for everyone but the tenant.
            assert (await address(renter, item["id"])).status_code == 409
            assert (await address(owner, item["id"])).status_code == 409
            assert (await other.get(f"{ROOT}/{item['id']}")).status_code == 404
            assert (await act(other, item["id"], "cancel", 1)).status_code == 404
            assert (await address(other, item["id"])).status_code == 404
            # Only the side that did not propose the time may confirm it.
            assert (await act(renter, item["id"], "confirm", 1)).status_code == 409
            later = slot(days=3, hour=14)
            proposed = await act(owner, item["id"], "propose", 1, starts_at=later.isoformat())
            assert proposed.status_code == 200 and proposed.json()["state"] == "proposed"
            assert (await act(owner, item["id"], "confirm", 2)).status_code == 409
            assert (await act(renter, item["id"], "confirm", 1)).status_code == 409  # stale
            assert (await renter.get(ROOT)).json()["needs_response"] == 1
            confirmed = await act(renter, item["id"], "confirm", 2)
            assert confirmed.status_code == 200, confirmed.json()
            assert confirmed.json()["state"] == "confirmed"
            assert confirmed.json()["address_available"] is True
            released = await address(renter, item["id"])
            assert released.status_code == 200
            assert released.json() == {"address": FIELDS["private_address"]}
            assert "no-store" in released.headers["cache-control"]
            assert len((await owner.get(f"{ROOT}/{item['id']}")).json()["address_views"]) == 1
            assert (await renter.get(f"{ROOT}/{item['id']}")).json()["address_views"] == []
            # Rescheduling a confirmed viewing withdraws the address until confirmed again.
            moved = slot(days=4, hour=9, minute=30)
            rescheduled = await act(renter, item["id"], "propose", 3, starts_at=moved.isoformat())
            assert rescheduled.json()["state"] == "proposed"
            assert rescheduled.json()["address_available"] is False
            assert (await address(renter, item["id"])).status_code == 409
            assert (await act(renter, item["id"], "outcome", 4, attended=True)).status_code == 409
            assert (await act(owner, item["id"], "confirm", 4)).json()["state"] == "confirmed"
            # After the start time either side records the outcome once.
            clock(monkeypatch, moved.astimezone(UTC) + timedelta(hours=1))
            assert (await act(owner, item["id"], "cancel", 5)).status_code == 409
            done = await act(owner, item["id"], "outcome", 5, attended=True)
            assert done.status_code == 200 and done.json()["state"] == "completed"
            assert (await act(renter, item["id"], "outcome", 6, attended=False)).status_code == 409
            # The address closes one day after the start time.
            clock(monkeypatch, moved.astimezone(UTC) + timedelta(days=2))
            assert (await address(renter, item["id"])).status_code == 409
            history = (await renter.get(f"{ROOT}/{item['id']}")).json()["events"]
            assert [(event["actor"], event["action"]) for event in history] == [
                ("tenant", "request"),
                ("owner", "propose"),
                ("tenant", "confirm"),
                ("tenant", "propose"),
                ("owner", "confirm"),
                ("owner", "attended"),
            ]
            assert [event["sequence"] for event in history] == [1, 2, 3, 4, 5, 6]
            async with auth_env.engine.connect() as db:
                assert await db.scalar(select(func.count()).select_from(ViewingAddressReveal)) == 1


async def test_address_withheld_without_opt_in_and_unconfirmed_times_expire(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await publish_sharing_address(
                auth_env, owner, admin, verifier, monkeypatch, share=False
            )
            await tenant(auth_env, renter)
            first = (await request(renter, parent, slot(days=2))).json()
            assert first["address_shared"] is False
            confirmed = await act(owner, first["id"], "confirm", 1)
            assert confirmed.json()["state"] == "confirmed"
            assert confirmed.json()["address_available"] is False
            assert (await address(renter, first["id"])).status_code == 409
            assert (await act(owner, first["id"], "cancel", 2)).json()["state"] == "cancelled"
            assert (await act(renter, first["id"], "cancel", 3)).status_code == 409
            # An unconfirmed time that passes shows as expired and cannot be confirmed.
            second = (await request(renter, parent, slot(days=2, hour=11))).json()
            clock(monkeypatch, datetime.fromisoformat(second["starts_at"]) + timedelta(minutes=1))
            assert (await renter.get(f"{ROOT}/{second['id']}")).json()["state"] == "expired"
            assert (await act(owner, second["id"], "confirm", 1)).status_code == 409
            assert (await owner.get(ROOT)).json()["needs_response"] == 0
            # An expired request no longer blocks a new one for the same rental.
            third = await request(renter, parent, slot(days=4))
            assert third.status_code == 200, third.json()


async def test_owner_declines_and_unpublished_listings_cannot_be_arranged(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await publish_sharing_address(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            first = (await request(renter, parent)).json()
            assert (await act(renter, first["id"], "decline", 1)).status_code == 409
            declined = await act(owner, first["id"], "decline", 1)
            assert declined.json()["state"] == "declined" and declined.json()["actions"] == []
            second = (await request(renter, parent, slot(days=3))).json()
            original = publication_service.current_status

            async def withdrawn(database, parent_row, timestamp=None):
                state, review, event = await original(database, parent_row, timestamp)
                return "unpublished", review, event

            monkeypatch.setattr(publication_service, "current_status", withdrawn)
            assert (await request(renter, parent, slot(days=5))).status_code == 404
            assert (await act(owner, second["id"], "confirm", 1)).status_code == 404
            proposal = slot(days=6).isoformat()
            assert (
                await act(owner, second["id"], "propose", 1, starts_at=proposal)
            ).status_code == 404
            # Either side can still cancel a viewing for a listing that stopped being published.
            assert (await act(renter, second["id"], "cancel", 1)).json()["state"] == "cancelled"


async def test_viewing_caps_and_concurrent_changes(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await publish_sharing_address(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            item = (await request(renter, parent)).json()
            # The owner confirming and the tenant cancelling the same version: one wins.
            results = await asyncio.gather(
                act(owner, item["id"], "confirm", 1), act(renter, item["id"], "cancel", 1)
            )
            assert sorted(result.status_code for result in results) == [200, 409]
            async with auth_env.engine.connect() as db:
                events = await db.scalar(
                    select(func.count())
                    .select_from(ViewingEvent)
                    .where(ViewingEvent.viewing_id == uuid.UUID(item["id"]))
                )
                assert events == 2
            current = (await renter.get(f"{ROOT}/{item['id']}")).json()
            if current["state"] != "cancelled":
                assert (await act(renter, item["id"], "cancel", 2)).status_code == 200
            # Upcoming viewings of other rentals count against the active limit.
            draft = (await create(owner)).json()["id"]
            async with auth_env.engine.begin() as db:
                tenant_id, owner_id = (
                    await db.execute(
                        select(Viewing.tenant_id, Viewing.owner_id).where(
                            Viewing.id == uuid.UUID(item["id"])
                        )
                    )
                ).one()
                moment = datetime.now(UTC)
                await db.execute(
                    Viewing.__table__.insert().values(
                        id=uuid.uuid4(),
                        property_id=uuid.UUID(draft),
                        tenant_id=tenant_id,
                        owner_id=owner_id,
                        request_id=uuid.uuid4(),
                        state="requested",
                        starts_at=moment + timedelta(days=3),
                        proposed_by="tenant",
                        version=1,
                        created_at=moment - timedelta(days=2),
                        updated_at=moment - timedelta(days=2),
                    )
                )
            monkeypatch.setattr(viewing_service, "MAX_ACTIVE", 1)
            assert (await request(renter, parent)).status_code == 409
            monkeypatch.setattr(viewing_service, "MAX_ACTIVE", 3)
            # One request so far today; the daily request limit counts cancelled ones too.
            monkeypatch.setattr(viewing_service, "DAILY_REQUESTS", 1)
            assert (await request(renter, parent)).status_code == 429


async def test_viewing_writes_are_rate_limited(auth_env):
    async with auth_env.client(viewing_write_limit=2) as renter:
        await tenant(auth_env, renter)
        for _ in range(2):
            assert (await request(renter, str(uuid.uuid4()))).status_code == 404
        assert (await request(renter, str(uuid.uuid4()))).status_code == 429


def test_only_ordinary_tenants_can_request_viewings():
    assert "viewings:request" in permissions_for(["tenant"])
    assert "viewings:request" in permissions_for(["tenant", "landlord"])
    for roles in (["landlord"], ["administrator"], ["tenant", "administrator"]):
        assert "viewings:request" not in permissions_for(roles)


def test_viewing_times_follow_daylight_quarter_hours():
    moment = datetime(2026, 11, 5, 9, 0, tzinfo=UTC)
    good = datetime(2026, 11, 7, 16, 0, tzinfo=UTC)  # 17:00 Lagos time
    assert viewing_service.valid_time(good, moment) == good
    for bad in (
        datetime(2026, 11, 7, 16, 15, tzinfo=UTC),  # 17:15 Lagos time
        datetime(2026, 11, 7, 6, 45, tzinfo=UTC),  # 07:45 Lagos time
        datetime(2026, 11, 7, 9, 0, 30, tzinfo=UTC),
        datetime(2026, 11, 6, 8, 45, tzinfo=UTC),  # under 24 hours ahead
        datetime(2026, 12, 6, 9, 0, tzinfo=UTC),  # over 30 days ahead
    ):
        with pytest.raises(HTTPException):
            viewing_service.valid_time(bad, moment)


async def test_expired_availability_blocks_new_viewings(auth_env, monkeypatch):
    # SRS 17 and 41: once availability expires, no new viewing can be requested or confirmed.
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await publish_sharing_address(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            first = await request(renter, parent)
            assert first.status_code == 200
            later = datetime.now(UTC) + timedelta(days=8)
            monkeypatch.setattr(publication_service, "now", lambda: later)
            assert (await request(renter, parent, slot(days=3))).status_code == 404
            assert (await act(owner, first.json()["id"], "confirm", 1)).status_code == 404
            async with auth_env.engine.begin() as db:
                assert await db.scalar(select(func.count()).select_from(Viewing)) == 1
                assert await db.scalar(select(func.count()).select_from(ViewingAddressReveal)) == 0
