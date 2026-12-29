import re
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.permissions import permissions_for
from app.services import public_listing as listing_service
from app.services import publication as publication_service
from tests.auth.support import csrf
from tests.auth.test_area_work import tenant_session
from tests.auth.test_publication import (
    availability,
    decide,
    options,
    passed_without_outcome,
    prepare,
)
from tests.auth.test_review import FIELDS
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
ROOT = "/api/v1/listings"
PRIVATE = (
    FIELDS["label"],
    FIELDS["area_description"],
    FIELDS["description"],
    FIELDS["private_address"],
    "Synthetic owner",
    "synthetic inspection",
    "owner@example.com",
    "+2348000000101",
    "review-admin@example.com",
    "reviewer@example.com",
    "share_",
    "caution deposit",
)
PUBLIC_FIELDS = {
    "id",
    "neighbourhood",
    "property_type",
    "bedrooms",
    "bathrooms",
    "furnishing",
    "water_supply",
    "electricity_connection",
    "parking",
    "fenced_compound",
    "security_presence",
    "internet_connection",
    "owner_replies_quickly",
    "rent_amount_kobo",
    "rent_period",
    "upfront_periods",
    "available_from",
    "charges",
    "costs",
    "photo_ids",
    "checks",
    "availability_confirmed_on",
    "contact_options",
    "viewing_address_shared",
    "description",
    "area_description",
    "street",
    "street_agreed",
}
# Decision 219: the owner's two descriptions show on the listing page, never in search.
OWNER_TEXT = (FIELDS["area_description"], FIELDS["description"])


def hidden(parent, response):
    assert response.status_code == 404, response.status_code
    assert response.json() == {"detail": "Listing not found."}


async def listed(client):
    response = await client.get(ROOT)
    assert response.status_code == 200, response.status_code
    return [item["id"] for item in response.json()["items"]]


async def test_published_listing_shows_only_structured_reviewed_fields(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as visitor,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            hidden(parent, await visitor.get(f"{ROOT}/{parent}"))
            assert parent not in await listed(visitor)
            assert (await decide(admin, parent)).status_code == 200
            response = await visitor.get(f"{ROOT}/{parent}")
            assert response.status_code == 200, response.status_code
            assert "no-store" in response.headers["cache-control"]
            listing = response.json()
            assert set(listing) == PUBLIC_FIELDS
            assert listing["property_type"] == "flat" and listing["neighbourhood"]
            assert listing["costs"]["total_mandatory_move_in_kobo"] == 235_000_000
            assert all(
                set(charge)
                == {
                    "category",
                    "amount_kobo",
                    "currency",
                    "mandatory",
                    "refundability",
                    "frequency",
                    "due_before_move_in_kobo",
                }
                for charge in listing["charges"]
            )
            assert [check["category"] for check in listing["checks"]] == [
                "identity",
                "letting_authority",
                "photo_location",
                "property_visit",
            ]
            assert all(
                re.fullmatch(r"\d{4}-\d{2}", check["checked_month"]) for check in listing["checks"]
            )
            assert listing["description"] == FIELDS["description"]
            assert listing["area_description"] == FIELDS["area_description"]
            for value in PRIVATE:
                if value not in OWNER_TEXT:
                    assert value.casefold() not in response.text.casefold(), value
            assert await listed(visitor) == [parent]
            page = (await visitor.get(ROOT)).text
            assert all(value.casefold() not in page.casefold() for value in PRIVATE)
            [photo] = listing["photo_ids"]
            image = await visitor.get(f"{ROOT}/{parent}/photos/{photo}")
            assert image.status_code == 200 and image.headers["content-type"] == "image/webp"
            assert "no-store" in image.headers["cache-control"]
            assert image.content[:4] == b"RIFF"
            assert (await visitor.get(f"{ROOT}/{parent}/photos/{uuid.uuid4()}")).status_code == 404
            hidden(parent, await visitor.get(f"{ROOT}/{uuid.uuid4()}"))
            # Marking the unit rented hides the listing and its photographs at once.
            assert (await availability(owner, parent, "rented")).status_code == 200
            hidden(parent, await visitor.get(f"{ROOT}/{parent}"))
            assert (await visitor.get(f"{ROOT}/{parent}/photos/{photo}")).status_code == 404
            assert await listed(visitor) == []
            assert (await availability(owner, parent)).status_code == 200
            assert (await visitor.get(f"{ROOT}/{parent}")).status_code == 200
            # A suspension looks exactly like an unknown listing.
            suspended = await decide(admin, parent, "suspend", suspend_reason="evidence_concern")
            assert suspended.status_code == 200, suspended.status_code
            hidden(parent, await visitor.get(f"{ROOT}/{parent}"))
            assert (await visitor.get(f"{ROOT}/{parent}/photos/{photo}")).status_code == 404
            assert await listed(visitor) == []


async def test_stale_availability_hides_the_public_listing(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as visitor,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            assert (await decide(admin, parent)).status_code == 200
            assert (await visitor.get(f"{ROOT}/{parent}")).status_code == 200
            later = datetime.now(UTC) + timedelta(days=8)
            monkeypatch.setattr(publication_service, "now", lambda: later)
            hidden(parent, await visitor.get(f"{ROOT}/{parent}"))
            assert await listed(visitor) == []


async def test_public_reads_are_rate_limited(auth_env):
    async with auth_env.client(listing_public_read_ip_limit=2) as visitor:
        for _ in range(2):
            assert (await visitor.get(ROOT)).status_code == 200
        assert (await visitor.get(f"{ROOT}/{uuid.uuid4()}")).status_code == 429


SUMMARY_FIELDS = {
    "id",
    "neighbourhood",
    "property_type",
    "bedrooms",
    "furnishing",
    "rent_amount_kobo",
    "rent_period",
    "annual_equivalent_rent_kobo",
    "total_mandatory_move_in_kobo",
    "available_from",
    "availability_confirmed_on",
    "checks",
    "photo_id",
    "bathrooms",
    "water_supply",
    "electricity_connection",
    "photo_count",
}
OTHER_FURNISHING = {
    "unfurnished": "furnished",
    "semi_furnished": "furnished",
    "furnished": "unfurnished",
}


async def search(client, **filters):
    response = await client.get(ROOT, params=filters)
    assert response.status_code == 200, (response.status_code, response.text)
    return response.json()


async def found(client, **filters):
    return [item["id"] for item in (await search(client, **filters))["items"]]


# SRS-A-004: the standard fixture answers no street questions.
NO_STREET = {
    name: 0
    for name in (
        "road_answered",
        "road_tarred",
        "water_source_answered",
        "borehole",
        "flooding_answered",
        "flooding_seen",
    )
}


async def area_rentals(client):
    response = await client.get(f"{ROOT}/areas")
    assert response.status_code == 200, response.status_code
    assert "no-store" in response.headers["cache-control"]
    return {item["area_id"]: item for item in response.json()["items"]}


async def test_search_filters_use_backend_costs_and_never_substitute_areas(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as visitor,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            areas = (await visitor.get("/api/v1/areas")).json()["items"]
            assert len(areas) == 2
            # Nothing is found before approval, even in a supported area.
            for area in areas:
                page = await search(visitor, area=area["id"])
                assert page["items"] == [] and page["area_supported"] is True
            # Decision 222: every approved area is counted, and nothing before approval.
            counts = await area_rentals(visitor)
            assert set(counts) == {area["id"] for area in areas}
            assert all(item["houses"] == 0 for item in counts.values())
            assert (await decide(admin, parent)).status_code == 200
            listing = (await visitor.get(f"{ROOT}/{parent}")).json()
            page = await search(visitor)
            assert page["complete"] is True and page["area_supported"] is True
            [item] = page["items"]
            assert set(item) == SUMMARY_FIELDS
            costs = listing["costs"]
            assert item["annual_equivalent_rent_kobo"] == costs["annual_equivalent_rent_kobo"]
            assert item["total_mandatory_move_in_kobo"] == 235_000_000
            assert item["checks"] == listing["checks"] and len(item["checks"]) == 4
            assert item["availability_confirmed_on"] == listing["availability_confirmed_on"]
            for value in PRIVATE:
                assert value.casefold() not in str(page).casefold(), value
            [home] = [area["id"] for area in areas if await found(visitor, area=area["id"])]
            [other] = [area["id"] for area in areas if area["id"] != home]
            assert await found(visitor, area=other) == []
            counts = await area_rentals(visitor)
            assert (
                counts[other]
                == {
                    "area_id": other,
                    "houses": 0,
                    "lowest_annual_rent_kobo": None,
                    "water_present": 0,
                    "electricity_present": 0,
                }
                | NO_STREET
            )
            assert (
                counts[home]
                == {
                    "area_id": home,
                    "houses": 1,
                    "lowest_annual_rent_kobo": costs["annual_equivalent_rent_kobo"],
                    "water_present": int(listing["water_supply"] == "present"),
                    "electricity_present": int(listing["electricity_connection"] == "present"),
                }
                | NO_STREET
            )
            # An uncovered area is reported honestly, never replaced by a nearby one.
            unknown = await search(visitor, area=str(uuid.uuid4()))
            assert unknown["items"] == [] and unknown["area_supported"] is False
            move_in = item["total_mandatory_move_in_kobo"] // 100
            annual = item["annual_equivalent_rent_kobo"] // 100
            available = date.fromisoformat(listing["available_from"])
            matching = {
                "area": home,
                "property_type": listing["property_type"],
                "min_bedrooms": listing["bedrooms"],
                "furnishing": listing["furnishing"],
                "max_annual_rent": annual,
                "max_move_in": move_in,
                "available_by": available.isoformat(),
                "sort": "move_in",
            }
            assert await found(visitor, **matching) == [parent]
            for name, value in (
                ("property_type", "house" if listing["property_type"] != "house" else "flat"),
                ("min_bedrooms", listing["bedrooms"] + 1),
                ("furnishing", OTHER_FURNISHING[listing["furnishing"]]),
                ("max_annual_rent", annual - 1),
                ("max_move_in", move_in - 1),
                ("available_by", (available - timedelta(days=1)).isoformat()),
            ):
                assert await found(visitor, **(matching | {name: value})) == [], name
            for bad in ({"min_bedrooms": -1}, {"max_move_in": 0}, {"sort": "cheapest"}):
                assert (await visitor.get(ROOT, params=bad)).status_code == 422
            # Filters never reveal a listing that stopped being eligible.
            assert (await availability(owner, parent, "rented")).status_code == 200
            assert await found(visitor, **matching) == []
            assert (await area_rentals(visitor))[home]["houses"] == 0


async def test_search_pages_report_further_results(auth_env, monkeypatch):
    # The checked index has no scan cap, so every page is complete (decision 177).
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    monkeypatch.setattr(listing_service, "PAGE_SIZE", 0)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as visitor,
        ):
            page = await search(visitor)
            assert page["items"] == [] and page["has_more"] is False
            parent = await prepare(auth_env, owner, admin, verifier)
            assert (await decide(admin, parent)).status_code == 200
            page = await search(visitor)
            assert page["items"] == [] and page["has_more"] is True
            assert page["complete"] is True


async def saved(client):
    response = await client.get(f"{ROOT}/saved")
    assert response.status_code == 200, response.status_code
    assert "no-store" in response.headers["cache-control"]
    return response.json()


async def change(client, method, parent, token=None):
    token = token or await csrf(client)
    return await client.request(method, f"{ROOT}/{parent}/saved", headers={"X-CSRF-Token": token})


async def test_tenants_save_only_published_listings_and_see_nothing_after(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as tenant,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            await tenant_session(auth_env, tenant)
            # Unpublished and unknown listings get the public 404, so saving reveals nothing.
            hidden(parent, await change(tenant, "PUT", parent))
            hidden(parent, await change(tenant, "PUT", uuid.uuid4()))
            assert (await decide(admin, parent)).status_code == 200
            assert (await guest.get(f"{ROOT}/saved")).status_code == 401
            assert (await change(guest, "PUT", parent)).status_code == 401
            assert (await change(tenant, "PUT", parent, token="wrong")).status_code == 403
            assert (await change(admin, "PUT", parent)).status_code == 403
            assert (await admin.get(f"{ROOT}/saved")).status_code == 403
            assert await saved(tenant) == {"items": [], "limit": 200}
            for _ in range(2):  # idempotent
                assert (await change(tenant, "PUT", parent)).status_code == 204
            [item] = (await saved(tenant))["items"]
            assert item["property_id"] == parent and item["listing"]["id"] == parent
            assert set(item["listing"]) == SUMMARY_FIELDS
            # Once the listing stops being published only "unavailable" remains.
            assert (await availability(owner, parent, "rented")).status_code == 200
            [item] = (await saved(tenant))["items"]
            assert item["listing"] is None
            assert set(item) == {"property_id", "saved_at", "listing"}
            hidden(parent, await change(tenant, "PUT", parent))
            for _ in range(2):
                assert (await change(tenant, "DELETE", parent)).status_code == 204
            assert (await saved(tenant))["items"] == []
            assert (await availability(owner, parent)).status_code == 200
            monkeypatch.setattr(listing_service, "MAX_SAVED", 0)
            limited = await change(tenant, "PUT", parent)
            assert limited.status_code == 409 and "save up to 0" in limited.json()["detail"]


async def test_saved_listing_writes_are_rate_limited(auth_env):
    async with auth_env.client(saved_listing_write_limit=2) as tenant:
        await tenant_session(auth_env, tenant)
        for _ in range(2):
            assert (await change(tenant, "DELETE", uuid.uuid4())).status_code == 204
        assert (await change(tenant, "DELETE", uuid.uuid4())).status_code == 429


def test_only_ordinary_tenants_can_save():
    assert "listings:save" in permissions_for(["tenant"])
    assert "listings:save" in permissions_for(["tenant", "landlord"])
    for roles in (
        ["landlord"],
        ["administrator"],
        ["tenant", "administrator"],
        ["property_verifier"],
    ):
        assert "listings:save" not in permissions_for(roles)
