"""Decision 228: renters' new-house alerts."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.house_alert import HouseAlert
from app.models.notice import Notice
from app.models.public_index import PublicListingRow
from app.services import house_alert, public_index
from tests.auth.support import PASSWORD, post
from tests.auth.test_enquiry import published, tenant
from tests.auth.test_publication import options
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
PATH = "/api/v1/auth/house-alerts"


async def alert(client, **fields):
    return await post(client, "house-alerts", fields)


async def test_alerts_email_a_matching_new_house_once(auth_env, monkeypatch):
    factory = async_sessionmaker(auth_env.engine, expire_on_commit=False)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as other,
        ):
            await tenant(auth_env, renter)
            await tenant(auth_env, other, "other@example.com", "+2348000000303")
            assert (await renter.get(PATH)).json() == {"items": [], "limit": 3}
            # Any type, and flats, both within budget: match (still one notice per house).
            # A 1-naira budget does not match.
            made = await alert(renter, max_annual_rent=100_000_000)
            assert made.status_code == 200, made.json()
            [mine] = made.json()["items"]
            assert mine["max_annual_rent_kobo"] == 10_000_000_000 and mine["area"] is None
            assert (await alert(renter, max_annual_rent=1)).status_code == 200
            assert (
                await alert(renter, property_type="flat", max_annual_rent=100_000_000)
            ).status_code == 200
            full = await alert(renter, property_type="house")
            assert full.status_code == 409
            assert (await alert(other, area_id=str(uuid.uuid4()))).status_code == 422
            assert (await alert(other, property_type="castle")).status_code == 422
            # Another person's alert looks unknown.
            assert (await post(other, f"house-alerts/{mine['id']}/remove", {})).status_code == 404

            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            assert await public_index.refresh(factory, uuid.UUID(parent))
            async with auth_env.engine.begin() as db:
                row = (
                    await db.execute(
                        select(
                            PublicListingRow.property_type, PublicListingRow.annual_rent_kobo
                        ).where(PublicListingRow.property_id == uuid.UUID(parent))
                    )
                ).one()
            assert row.property_type == "flat" and row.annual_rent_kobo > 100
            # Staff and the owner have no alerts; the matching renter gets exactly one notice.
            assert (await admin.get(PATH)).status_code == 403
            assert await house_alert.queue_matches(factory) == 1
            assert await house_alert.queue_matches(factory) == 0  # once per house
            notices = (await renter.get("/api/v1/auth/notices")).json()["items"]
            [item] = [entry for entry in notices if entry["kind"] == "house_alert"]
            assert item["link"] == f"/listings/{parent}"
            assert "matches your alert" in item["text"]
            others = (await other.get("/api/v1/auth/notices")).json()["items"]
            assert not [entry for entry in others if entry["kind"] == "house_alert"]

            # The data download has the alerts; nothing about other people.
            download = (await post(renter, "privacy/export", {"password": PASSWORD})).json()
            assert len(download["house_alerts"]) == 3
            assert json.dumps(download["house_alerts"]).count("@") == 0

            # Removing works for the owner of the alert only, and frees a place.
            removed = await post(renter, f"house-alerts/{mine['id']}/remove", {})
            assert removed.status_code == 200 and len(removed.json()["items"]) == 2
            assert (await alert(renter, property_type="house")).status_code == 200

            # Expired alerts are deleted by the worker and never shown.
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(HouseAlert).values(
                        created_at=datetime.now(UTC) - timedelta(days=91),
                        expires_at=datetime.now(UTC) - timedelta(days=1),
                    )
                )
            assert (await renter.get(PATH)).json()["items"] == []
            assert await house_alert.queue_matches(factory) == 0
            async with auth_env.engine.begin() as db:
                assert await db.scalar(select(func.count()).select_from(HouseAlert)) == 0
                assert (
                    await db.scalar(
                        select(func.count()).select_from(Notice).where(Notice.kind == "house_alert")
                    )
                    == 1
                )
