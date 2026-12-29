"""SRS-A-003 (decision 204): owners list their own houses; reports and staff can hide them."""

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, update

from app.models.auth import User
from app.models.owner_listing import OwnerListingEvent
from app.services import media, phone_rule
from tests.auth.support import migrate
from tests.auth.test_enquiry import tenant
from tests.auth.test_geography import choose
from tests.auth.test_lifecycle import administrator
from tests.auth.test_listing_details import save_details
from tests.auth.test_media import runtime
from tests.auth.test_photo import upload as upload_photo
from tests.auth.test_pilot import approved_payload, setup_registry
from tests.auth.test_pilot import record as record_pilot
from tests.auth.test_property import ROOT as PROPERTIES
from tests.auth.test_property import write
from tests.auth.test_publication import availability, options
from tests.auth.test_report import file, moderate
from tests.auth.test_review import prepare_review
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
LISTINGS = "/api/v1/listings"


async def ready(auth_env, owner, phone=True):
    """A complete private draft in an open area with a processed photo, not yet listed."""
    async with auth_env.client() as policy:
        _, region, area, second, _ = await setup_registry(auth_env, policy)
        recorded = await record_pilot(policy, approved_payload(region, [area, second]))
        assert recorded.status_code == 200, recorded.json()
    _, parent = await prepare_review(auth_env, owner)
    assert (await choose(owner, parent, area)).status_code == 200
    assert (await upload_photo(owner, parent)).status_code == 200
    assert await media.run_one(*runtime(owner))
    assert (await save_details(owner, parent)).status_code == 200
    if phone:
        await confirm_phone(auth_env, datetime.now(UTC))
    assert (await availability(owner, parent)).status_code == 200
    return parent


async def confirm_phone(auth_env, moment):
    async with auth_env.engine.begin() as db:
        await db.execute(
            update(User)
            .where(User.email == "owner@example.com")
            .values(phone_verified_at=moment, verified_phone="+2348000000101" if moment else None)
        )


async def status(owner, parent):
    response = await owner.get(f"{PROPERTIES}/{parent}/listing")
    assert response.status_code == 200, response.status_code
    assert "no-store" in response.headers["cache-control"]
    return response.json()


async def publish(owner, parent, confirmed=True, version=None):
    if version is None:
        version = (await status(owner, parent))["version"]
    return await write(
        owner,
        f"/{parent}/listing/publish",
        {"expected_version": version, "confirmed": confirmed},
    )


async def unpublish(owner, parent):
    version = (await status(owner, parent))["version"]
    return await write(owner, f"/{parent}/listing/unpublish", {"expected_version": version})


async def shown(client, parent):
    return (await client.get(f"{LISTINGS}/{parent}")).status_code == 200


async def found(client):
    return [item["id"] for item in (await client.get(LISTINGS)).json()["items"]]


async def test_owner_lists_after_the_declaration_and_tenants_see_it_unchecked(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await ready(auth_env, owner)
            before = await status(owner, parent)
            assert before["state"] == "not_listed" and before["published"] is False
            assert before["can_publish"] is True and before["version"] == 0
            assert all(item["status"] == "complete" for item in before["checks"])
            assert "fake listings are removed" in before["declaration"]
            assert not await shown(guest, parent)
            # No declaration, a stale version or a second listing are all refused.
            assert (await publish(owner, parent, confirmed=False)).status_code == 422
            assert (await publish(owner, parent, version=3)).status_code == 409
            listed = await publish(owner, parent)
            assert listed.status_code == 200, listed.json()
            assert listed.json()["published"] is True and listed.json()["state"] == "listed"
            assert (await publish(owner, parent, version=1)).status_code == 409
            # Tenants see it straight away, honestly labelled as not checked.
            page = await guest.get(f"{LISTINGS}/{parent}")
            assert page.status_code == 200 and page.json()["checks"] == []
            [photo] = page.json()["photo_ids"]
            assert (await guest.get(f"{LISTINGS}/{parent}/photos/{photo}")).status_code == 200
            assert await found(guest) == [parent]
            # Rented hides it at once; available again shows it again.
            assert (await availability(owner, parent, "rented")).status_code == 200
            assert not await shown(guest, parent) and await found(guest) == []
            assert (await availability(owner, parent)).status_code == 200
            assert await shown(guest, parent)
            # The owner can take it down and put it back up.
            down = await unpublish(owner, parent)
            assert down.status_code == 200 and down.json()["state"] == "unlisted"
            assert not await shown(guest, parent)
            assert (await publish(owner, parent)).status_code == 200
            assert await shown(guest, parent)
            async with auth_env.engine.connect() as db:
                actions = (
                    await db.scalars(
                        select(OwnerListingEvent.action).order_by(OwnerListingEvent.version)
                    )
                ).all()
            assert actions == ["listed", "unlisted", "listed"]


def texts_on(monkeypatch):
    """Decision 214: real texts work, so a confirmed phone is required again."""
    monkeypatch.setattr(phone_rule, "configure", lambda settings: None)
    monkeypatch.setattr(phone_rule, "_required", True)


async def test_missing_items_block_listing_and_lapses_hide_it(auth_env, monkeypatch):
    texts_on(monkeypatch)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as stranger,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await ready(auth_env, owner, phone=False)
            before = await status(owner, parent)
            assert before["can_publish"] is False
            [missing] = [item for item in before["checks"] if item["status"] != "complete"]
            assert missing["key"] == "phone"
            assert (await publish(owner, parent)).status_code == 409
            # Nobody else can read or list another owner's house.
            await tenant(auth_env, stranger, "stranger@example.com")
            assert (await stranger.get(f"{PROPERTIES}/{parent}/listing")).status_code in {403, 404}
            await confirm_phone(auth_env, datetime.now(UTC))
            assert (await publish(owner, parent)).status_code == 200
            assert await shown(guest, parent)
            # Losing a requirement hides the listing without any job running.
            await confirm_phone(auth_env, None)
            assert not await shown(guest, parent)
            assert "phone" in (await status(owner, parent))["reasons"]


async def test_three_reports_hide_a_listing_and_staff_removal_is_final(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as staff,
            auth_env.client(**options(port)) as first,
            auth_env.client(**options(port)) as second,
            auth_env.client(**options(port)) as third,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await ready(auth_env, owner)
            assert (await publish(owner, parent)).status_code == 200
            await administrator(auth_env, staff, "moderator@example.com")
            for number, client in enumerate((first, second, third), 1):
                await tenant(auth_env, client, f"renter{number}@example.com", phone=None)
            assert (await file(first, "listing", parent)).status_code == 200
            assert (await file(second, "listing", parent)).status_code == 200
            assert await shown(guest, parent)  # two people are not enough
            assert (await file(third, "listing", parent)).status_code == 200
            assert not await shown(guest, parent)
            assert (await status(owner, parent))["reasons"] == ["reports"]
            cases = (await staff.get("/api/v1/auth/moderation/reports")).json()["items"]
            assert {case["publication_state"] for case in cases} == {"not_published"}
            one, two = cases[0]["id"], cases[1]["id"]
            assert (await moderate(staff, one, "claim", 1)).status_code == 200
            held = await moderate(staff, one, "suspend-listing", 2, reason="report_under_review")
            assert held.status_code == 200 and held.json()["publication_state"] == "suspended"
            removed = await status(owner, parent)
            assert removed["state"] == "removed" and removed["can_publish"] is False
            assert (await publish(owner, parent)).status_code == 409
            # No breach found: the listing comes back; two open reports no longer hide it.
            cleared = await moderate(staff, one, "resolve", 3, resolution="no_breach_found")
            assert cleared.status_code == 200, cleared.json()
            assert (await status(owner, parent))["state"] == "listed"
            assert await shown(guest, parent)
            # A policy breach removes it for good, even after the case is closed.
            assert (await moderate(staff, two, "claim", 1)).status_code == 200
            breach = await moderate(staff, two, "suspend-listing", 2, reason="policy_breach")
            assert breach.status_code == 200
            done = await moderate(staff, two, "resolve", 3, resolution="action_taken")
            assert done.status_code == 200
            assert (await status(owner, parent))["state"] == "removed"
            assert not await shown(guest, parent)
            assert (await publish(owner, parent)).status_code == 409


async def test_concurrent_listing_requests_have_one_winner(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(**options(port)) as owner:
            parent = await ready(auth_env, owner)
            results = await asyncio.gather(
                publish(owner, parent, version=0), publish(owner, parent, version=0)
            )
            assert sorted(result.status_code for result in results) == [200, 409]
            assert (await status(owner, parent))["version"] == 1


async def test_listing_requires_csrf(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(**options(port)) as owner:
            parent = await ready(auth_env, owner)
            body = {"expected_version": 0, "confirmed": True}
            route = f"{PROPERTIES}/{parent}/listing/publish"
            assert (await owner.post(route, json=body)).status_code == 403
            injected = await write(owner, f"/{parent}/listing/publish", {**body, "state": "x"})
            assert injected.status_code == 422
            assert (await status(owner, parent))["state"] == "not_listed"


async def test_migration_round_trip_drift_and_refusal_while_listings_exist(auth_env):
    await migrate(auth_env.database_url, "downgrade", "0047_google_sign_in")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    with synthetic_scanner() as (port, _):
        async with auth_env.client(**options(port)) as owner:
            parent = await ready(auth_env, owner)
            assert (await publish(owner, parent)).status_code == 200
    with pytest.raises(RuntimeError, match="Refusing to delete"):
        await migrate(auth_env.database_url, "downgrade", "0047_google_sign_in")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(func.count()).select_from(OwnerListingEvent)) == 1


async def test_without_texts_a_phone_is_not_needed_and_returns_when_texts_start(
    auth_env, monkeypatch
):
    # Decision 214: nobody can confirm a real phone until texts work, so it is not asked for.
    from tests.auth.test_enquiry import ask

    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await ready(auth_env, owner, phone=False)
            before = await status(owner, parent)
            assert before["can_publish"] is True
            assert "phone" not in [item["key"] for item in before["checks"]]
            assert (await publish(owner, parent)).status_code == 200
            assert await shown(guest, parent)
            await tenant(auth_env, renter, "renter@example.com", phone=None)
            asked = await ask(renter, parent)
            assert asked.status_code == 200, asked.json()
            # Texts start: the same listing is hidden until the owner confirms a phone.
            texts_on(monkeypatch)
            after = await status(owner, parent)
            assert after["published"] is False and "phone" in after["reasons"]
            # SRS-A-005: asking needs no phone, so the hidden house is simply not found.
            assert (await ask(renter, parent)).status_code == 404


async def test_renters_who_saved_a_house_hear_when_it_goes_or_its_rent_changes(auth_env):
    # Decision 243: only savers are told; repeats wait behind an unread notice.
    from tests.auth.support import csrf, post
    from tests.auth.test_rental import save as save_offer

    async def notices(client, kind):
        items = (await client.get("/api/v1/auth/notices")).json()["items"]
        return [item for item in items if item["kind"] == kind]

    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as saver,
            auth_env.client(**options(port)) as other,
        ):
            parent = await ready(auth_env, owner)
            assert (await publish(owner, parent)).status_code == 200
            await tenant(auth_env, saver, "saver@example.com", phone=None)
            await tenant(auth_env, other, "other@example.com", phone=None)
            token = await csrf(saver)
            saved = await saver.request(
                "PUT", f"{LISTINGS}/{parent}/saved", headers={"X-CSRF-Token": token}
            )
            assert saved.status_code in (200, 204), saved.status_code

            # The rent changes: the saver hears once, with a link to the house.
            offer = (await owner.get(f"{PROPERTIES}/{parent}/rental-offer")).json()["offer"]
            changed = await save_offer(
                owner, parent, offer["version"], rent_amount_kobo=offer["rent_amount_kobo"] + 100
            )
            assert changed.status_code == 200, changed.json()
            [rent] = await notices(saver, "saved_new_rent")
            assert rent["link"] == f"/listings/{parent}" and "rent" in rent["text"]
            again = await save_offer(
                owner, parent, offer["version"] + 1, rent_amount_kobo=offer["rent_amount_kobo"]
            )
            assert again.status_code == 200
            assert len(await notices(saver, "saved_new_rent")) == 1  # waits while unread
            assert not await notices(other, "saved_new_rent")
            assert not await notices(owner, "saved_new_rent")

            # Marked rented: the saver hears, with a link to their saved houses.
            assert (await availability(owner, parent, "rented")).status_code == 200
            [gone] = await notices(saver, "saved_gone")
            assert gone["link"] == "/account/saved-listings" and "rented" in gone["text"]
            assert not await notices(other, "saved_gone")
            # After reading it, taking the house off DWELLGROUND tells them again.
            assert (await availability(owner, parent)).status_code == 200
            read = await post(saver, "notices/read", {"up_to": gone["id"]})
            assert read.status_code == 200, read.json()
            assert (await unpublish(owner, parent)).status_code == 200
            assert len(await notices(saver, "saved_gone")) == 2
