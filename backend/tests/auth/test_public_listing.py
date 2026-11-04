import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.services import publication as publication_service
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
    "rent_amount_kobo",
    "rent_period",
    "upfront_periods",
    "available_from",
    "charges",
    "costs",
    "photo_ids",
    "checks",
    "availability_confirmed_on",
}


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
            for value in PRIVATE:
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
