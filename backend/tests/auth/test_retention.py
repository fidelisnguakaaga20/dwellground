"""Second F29 delivery, step 1: stale drafts and closed-report notes (decision 152)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.availability import AvailabilityEvent, RentalAvailability
from app.models.geography import PropertyLocation
from app.models.listing_details import ListingDetails, ListingDetailsEvent
from app.models.property import Property, PropertyEvent
from app.models.rental import RentalCharge, RentalEvent, RentalOffer
from app.models.report import UserReport, UserReportEvent
from app.services import retention
from tests.auth.test_availability import declare
from tests.auth.test_enquiry import published, tenant
from tests.auth.test_listing_details import save_details
from tests.auth.test_property import ROOT, create
from tests.auth.test_publication import options
from tests.auth.test_rental import property_record, save
from tests.auth.test_report import file, moderate
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
REPORTS = "/api/v1/auth"
OWN_TABLES = (
    PropertyEvent,
    ListingDetails,
    ListingDetailsEvent,
    RentalOffer,
    RentalCharge,
    RentalEvent,
    RentalAvailability,
    AvailabilityEvent,
)


def factory(auth_env):
    return async_sessionmaker(auth_env.engine, expire_on_commit=False)


async def due(auth_env):
    async with factory(auth_env)() as database:
        return await retention.due(database)


async def age_property(auth_env, property_id, days, children=True):
    old = datetime.now(UTC) - timedelta(days=days)
    parent = uuid.UUID(property_id)
    async with auth_env.engine.begin() as db:
        await db.execute(update(Property).where(Property.id == parent).values(updated_at=old))
        if children:
            await db.execute(
                update(RentalOffer).where(RentalOffer.property_id == parent).values(updated_at=old)
            )
            await db.execute(
                update(ListingDetails)
                .where(ListingDetails.property_id == parent)
                .values(updated_at=old)
            )
            await db.execute(
                update(PropertyLocation)
                .where(PropertyLocation.property_id == parent)
                .values(updated_at=old)
            )
            offers = select(RentalOffer.id).where(RentalOffer.property_id == parent)
            await db.execute(
                update(RentalAvailability)
                .where(RentalAvailability.offer_id.in_(offers))
                # The declaration and its deadline move back together (paired constraint).
                .values(
                    declared_at=RentalAvailability.declared_at - timedelta(days=days),
                    expires_at=RentalAvailability.expires_at - timedelta(days=days),
                )
            )


async def leftovers(auth_env, property_id):
    """Rows still linked to the property across its own private tables."""
    parent = uuid.UUID(property_id)
    async with auth_env.engine.connect() as db:
        offers = select(RentalOffer.id).where(RentalOffer.property_id == parent)
        total = await db.scalar(
            select(func.count()).select_from(Property).where(Property.id == parent)
        )
        for model in OWN_TABLES:
            column = model.offer_id if hasattr(model, "offer_id") else model.property_id
            target = column.in_(offers) if hasattr(model, "offer_id") else column == parent
            total += await db.scalar(select(func.count()).select_from(model).where(target))
        return total


async def test_bare_drafts_untouched_for_a_year_are_deleted_and_recent_ones_kept(auth_env):
    async with auth_env.client() as owner:
        _, stale = await property_record(auth_env, owner)
        assert (await save(owner, stale)).status_code == 200
        assert (await declare(owner, stale)).status_code == 200
        assert (await save_details(owner, stale)).status_code == 200
        fresh = (await create(owner, label="Synthetic Flat B")).json()["id"]
        assert await leftovers(auth_env, stale) > 8
        # A recent edit to any of the draft's own records keeps it.
        await age_property(auth_env, stale, 400, children=False)
        assert (await due(auth_env))["drafts"] == 0
        await age_property(auth_env, stale, 400)
        counts = await due(auth_env)
        assert counts["drafts"] == 1 and counts["drafts_retired"] == 0
        assert await retention.delete_stale_drafts(factory(auth_env)) == 1
        assert await retention.delete_stale_drafts(factory(auth_env)) == 0
        assert await leftovers(auth_env, stale) == 0
        assert (await owner.get(f"{ROOT}/{stale}")).status_code == 404
        assert (await owner.get(f"{ROOT}/{fresh}")).status_code == 200
        # Exactly one year minus a day is not yet due.
        await age_property(auth_env, fresh, 364)
        assert await retention.delete_stale_drafts(factory(auth_env)) == 0


async def test_linked_listings_are_held_and_old_report_notes_are_cleared(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            filed = await file(renter, "listing", parent, note="Private reporter note")
            assert filed.status_code == 200
            report_id = filed.json()["id"]
            assert (await moderate(admin, report_id, "claim", 1)).status_code == 200
            resolved = await moderate(
                admin,
                report_id,
                "resolve",
                2,
                resolution="no_breach_found",
                staff_note="Private staff note",
            )
            assert resolved.status_code == 200
            # A reviewed, published listing is never a stale draft, however old.
            await age_property(auth_env, parent, 800)
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(UserReport)
                    .where(UserReport.id == uuid.UUID(report_id))
                    .values(updated_at=datetime.now(UTC) - timedelta(days=729))
                )
            counts = await due(auth_env)
            assert counts["drafts"] == 0 and counts["listings"] == 0
            assert counts["reports"] == 0  # one day short of two years
            assert await retention.delete_stale_drafts(factory(auth_env)) == 0
            assert await leftovers(auth_env, parent) > 0
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(UserReport)
                    .where(UserReport.id == uuid.UUID(report_id))
                    .values(updated_at=datetime.now(UTC) - timedelta(days=731))
                )
            assert (await due(auth_env))["reports"] == 1
            assert await retention.redact_old_reports(factory(auth_env)) == 1
            assert await retention.redact_old_reports(factory(auth_env)) == 0
            async with auth_env.engine.connect() as db:
                row = (
                    await db.execute(
                        select(UserReport).where(UserReport.id == uuid.UUID(report_id))
                    )
                ).one()
                assert row.note == "" and row.reason == "false_availability"
                assert row.state == "resolved" and row.resolution == "no_breach_found"
                events = (
                    await db.execute(
                        select(
                            UserReportEvent.action,
                            UserReportEvent.detail,
                            UserReportEvent.staff_note,
                        )
                        .where(UserReportEvent.report_id == uuid.UUID(report_id))
                        .order_by(UserReportEvent.sequence)
                    )
                ).all()
                assert [event.action for event in events] == ["filed", "claimed", "resolved"]
                assert events[-1].detail == "no_breach_found"
                assert all(event.staff_note is None for event in events)
            # The reporter still sees the outcome of their report.
            [mine] = (await renter.get(f"{REPORTS}/reports")).json()["items"]
            assert mine["resolution"] == "no_breach_found"
            assert "Private reporter note" not in str(mine)


async def test_retention_job_runs_every_category_and_is_idempotent(auth_env):
    async with auth_env.client() as owner:
        _, stale = await property_record(auth_env, owner)
        await age_property(auth_env, stale, 400)
    first = await retention.run_once(factory(auth_env), settings=auth_env.settings())
    assert first == {
        "anonymised": 0,
        "drafts": 1,
        "retired": 0,
        "evidence": 0,
        "reports": 0,
        "sign_in_logs": 0,
        "stay_answers": 0,
    }
    second = await retention.run_once(factory(auth_env), settings=auth_env.settings())
    assert set(second.values()) == {0}
    async with factory(auth_env)() as database:
        assert set((await retention.due(database)).values()) == {0}
