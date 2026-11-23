"""The checked public listing index and its trigger-kept change marks (decision 177)."""

import asyncio
import importlib.util
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import Base
from app.models.availability import RentalAvailability
from app.models.public_index import PublicListingChange, PublicListingRow
from app.models.publication import ListingPublicationEvent
from app.models.verification_finding import VerificationFinding
from app.services import pilot as pilot_service
from app.services import public_index
from app.services import public_listing as listing_service
from app.services import publication as publication_service
from app.services import verification_finding as findings
from tests.auth.test_public_listing import ROOT, listed
from tests.auth.test_publication import (
    availability,
    decide,
    options,
    passed_without_outcome,
    prepare,
)
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
_spec = importlib.util.spec_from_file_location(
    "public_listing_index_migration",
    Path(__file__).resolve().parents[2] / "migrations/versions/0045_public_listing_index.py",
)
MIGRATION = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(MIGRATION)

# Reviewed: neither the publication check nor the public listing text reads these.
# Pilot tables are here because every read applies pilot coverage live.
NOT_FEEDING = {
    "contact_reveals",
    "listing_enquiries",
    "saved_listings",
    "stay_demand_answers",
    "external_identities",
    "google_attempts",
    "viewings",
    "user_reports",
    "rental_outcomes",
    "account_closure_requests",
    "account_lifecycle_events",
    "area_assignment_events",
    "area_assignments",
    "area_correction_events",
    "area_corrections",
    "area_observation_events",
    "area_observations",
    "audit_logs",
    "auth_challenges",
    "auth_rate_limits",
    "auth_sessions",
    "enquiry_messages",
    "evidence_derivative_pages",
    "evidence_events",
    "evidence_policy_head",
    "evidence_render_attempts",
    "evidence_render_jobs",
    "evidence_scan_attempts",
    "evidence_scan_jobs",
    "landlord_activations",
    "media_erasures",
    "mfa_backup_codes",
    "notice_deliveries",
    "notices",
    "notification_preferences",
    "phone_challenges",
    "pilot_head",
    "pilot_revisions",
    "rental_outcome_events",
    "staff_events",
    "staff_invites",
    "staff_mfa",
    "user_report_events",
    "user_roles",
    "viewing_address_reveals",
    "viewing_events",
    "viewing_feedback",
    "visit_photo_derivatives",
    "visit_photo_events",
    "visit_photo_render_attempts",
    "visit_photo_render_jobs",
    "visit_photo_scan_attempts",
    "visit_photo_scan_jobs",
}
# Tables the standard published-listing fixture fills; each must be exercised below.
FILLED = {
    "properties",
    "rental_offers",
    "rental_charges",
    "rental_availability",
    "availability_events",
    "rental_events",
    "listing_details",
    "listing_details_events",
    "property_photos",
    "photo_events",
    "media_jobs",
    "property_locations",
    "property_location_events",
    "listing_reviews",
    "review_events",
    "verification_assignments",
    "verification_assignment_events",
    "verification_findings",
    "verification_finding_events",
    "listing_publications",
    "listing_publication_events",
    "users",
    "geography_nodes",
    "evidence_policy_revisions",
}


def factory(auth_env):
    return async_sessionmaker(auth_env.engine, expire_on_commit=False)


async def shown_now(auth_env, parent):
    """Whether the index shows the listing, without re-checking anything first."""
    async with factory(auth_env)() as database, database.begin():
        try:
            await listing_service.detail(database, uuid.UUID(parent))
        except HTTPException as error:
            assert error.status_code == 404
            return False
    return True


async def marks(auth_env, parent):
    async with auth_env.engine.connect() as connection:
        return await connection.scalar(
            select(func.count())
            .select_from(PublicListingChange)
            .where(PublicListingChange.property_id == uuid.UUID(parent))
        )


async def row(auth_env, parent):
    async with factory(auth_env)() as database:
        return await database.get(PublicListingRow, uuid.UUID(parent))


def touches(parent):
    """A no-op SQL update for every marked table, limited to this listing's rows."""
    for table in MIGRATION.DIRECT:
        yield table, f"UPDATE {table} SET property_id = property_id WHERE property_id = :p"
    for table, column, source, key, owner in MIGRATION.VIA:
        if table == "properties":
            yield table, "UPDATE properties SET version = version WHERE id = :p"
        else:
            yield (
                table,
                f"UPDATE {table} SET {column} = {column} WHERE {column} IN "
                f"(SELECT {key} FROM {source} WHERE {owner} = :p)",
            )
    yield (
        "users",
        "UPDATE users SET status = status "
        "WHERE id = (SELECT owner_id FROM properties WHERE id = :p)",
    )
    for table in MIGRATION.EVERYTHING:
        yield (
            table,
            f"UPDATE {table} SET actor_user_id = actor_user_id WHERE CAST(:p AS uuid) IS NOT NULL",
        )


async def test_every_table_is_marked_or_reviewed_as_not_feeding(auth_env):
    async with auth_env.engine.connect() as connection:
        triggered = set(
            (
                await connection.scalars(
                    text(
                        "SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                        "WHERE t.tgname = 'public_listing_mark' AND NOT t.tgisinternal"
                    )
                )
            ).all()
        )
    tables = set(Base.metadata.tables) - {"public_listings", "public_listing_changes"}
    assert triggered.isdisjoint(NOT_FEEDING)
    # A new table must be given a trigger or added to the reviewed list.
    assert tables == triggered | NOT_FEEDING, sorted(tables ^ (triggered | NOT_FEEDING))


async def test_any_change_hides_the_listing_until_it_is_checked_again(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as visitor,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            assert not await shown_now(auth_env, parent)
            assert (await decide(admin, parent)).status_code == 200
            # The approval itself is a change: nothing shows until the check runs.
            assert not await shown_now(auth_env, parent)
            assert await listed(visitor) == [parent]
            assert await shown_now(auth_env, parent) and await marks(auth_env, parent) == 0
            exercised = set()
            for table, statement in touches(parent):
                # Plain SQL, as any code path or a manual change would do it.
                async with auth_env.engine.begin() as connection:
                    result = await connection.execute(text(statement), {"p": uuid.UUID(parent)})
                if table not in MIGRATION.EVERYTHING and result.rowcount == 0:
                    continue
                exercised.add(table)
                assert await marks(auth_env, parent) >= 1, table
                assert not await shown_now(auth_env, parent), table
                assert await public_index.catch_up(factory(auth_env), 5) >= 1, table
                assert await shown_now(auth_env, parent), table
                assert await marks(auth_env, parent) == 0, table
            assert FILLED <= exercised, sorted(FILLED - exercised)
            # A real change: marking the unit rented removes the row at the next check.
            assert (await availability(owner, parent, "rented")).status_code == 200
            assert not await shown_now(auth_env, parent)
            assert await listed(visitor) == []
            assert await row(auth_env, parent) is None


async def test_deadlines_and_age_hide_rows_without_any_check(auth_env, monkeypatch):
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
            assert await listed(visitor) == [parent]
            stored = await row(auth_env, parent)
            async with factory(auth_env)() as database:
                event = await database.scalar(
                    select(ListingPublicationEvent).where(
                        ListingPublicationEvent.property_id == uuid.UUID(parent)
                    )
                )
                declaration = await database.get(RentalAvailability, event.offer_id)
                deadlines = [declaration.expires_at]
                for category in publication_service.CHECKS:
                    head = await database.get(VerificationFinding, (uuid.UUID(parent), category))
                    deadlines.append((await findings.history(database, head)).expires_at)
            # The earliest of the availability confirmation's and each check's expiry.
            assert stored.valid_until == min(deadlines)
            real_now = publication_service.now
            # Too old: hidden without a check, shown again once checked.
            aged = stored.checked_at + listing_service.MAX_AGE + timedelta(seconds=1)
            assert aged < stored.valid_until
            monkeypatch.setattr(publication_service, "now", lambda: aged)
            assert not await shown_now(auth_env, parent)
            assert await public_index.catch_up(factory(auth_env), 5) == 1
            assert await shown_now(auth_env, parent)
            # Past the deadline: hidden with no check or job at all.
            monkeypatch.setattr(
                publication_service, "now", lambda: stored.valid_until + timedelta(seconds=1)
            )
            assert not await shown_now(auth_env, parent)
            assert await listed(visitor) == []
            monkeypatch.setattr(publication_service, "now", real_now)


async def test_pilot_coverage_is_applied_live_with_the_same_rule(auth_env, monkeypatch):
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
            assert await listed(visitor) == [parent]
            stored = await row(auth_env, parent)
            async with factory(auth_env)() as database:
                decision = pilot_service.values(await pilot_service.current(database))
            now = pilot_service.utc_now()
            others = [kind for kind in ("self_contained", "flat", "house") if kind != "flat"]
            variants = [
                {},
                {"neighborhood_ids": [uuid.uuid4()]},
                {"property_types": others},
                {"include_localities": not decision.include_localities},
                {"state": "draft"},
                {"valid_until": now - timedelta(seconds=1)},
                {"valid_from": now + timedelta(days=1)},
            ]
            outcomes = []
            for change in variants:
                variant = decision.model_copy(update=change)
                expected = (
                    pilot_service.coverage_reason(
                        variant,
                        stored.location_node_id,
                        stored.location_kind,
                        stored.location_parent_id,
                        stored.property_type,
                        now,
                    )
                    == "supported"
                )
                async with factory(auth_env)() as database:
                    found = await database.scalar(
                        select(PublicListingRow.property_id).where(
                            PublicListingRow.property_id == stored.property_id,
                            listing_service.coverage_clause(variant, now),
                        )
                    )
                assert (found is not None) == expected, change
                outcomes.append(expected)
            assert outcomes[0] is True and outcomes.count(False) >= 5


async def test_a_change_during_a_check_keeps_its_mark(auth_env, monkeypatch):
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
            original = public_index.checked

            async def racing(database, property_id, timestamp):
                values = await original(database, property_id, timestamp)
                # Another transaction changes the listing after the check read its data.
                async with auth_env.engine.begin() as other:
                    await other.execute(
                        text(
                            "UPDATE listing_details SET property_id = property_id "
                            "WHERE property_id = :p"
                        ),
                        {"p": property_id},
                    )
                return values

            monkeypatch.setattr(public_index, "checked", racing)
            assert await public_index.refresh(factory(auth_env), uuid.UUID(parent))
            monkeypatch.setattr(public_index, "checked", original)
            assert await row(auth_env, parent) is not None
            assert await marks(auth_env, parent) == 1
            assert not await shown_now(auth_env, parent)
            assert await listed(visitor) == [parent]


async def test_a_running_check_is_not_duplicated(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            assert (await decide(admin, parent)).status_code == 200
            key = uuid.UUID(parent)
            async with auth_env.engine.begin() as holder:
                await holder.execute(
                    select(
                        func.pg_advisory_xact_lock(
                            public_index.LOCK_NAMESPACE, func.hashtext(str(key))
                        )
                    )
                )
                assert await public_index.refresh(factory(auth_env), key) is False
                assert await marks(auth_env, parent) >= 1
            assert await public_index.refresh(factory(auth_env), key) is True
            assert await marks(auth_env, parent) == 0 and await shown_now(auth_env, parent)


async def test_a_failing_check_hides_only_that_listing(auth_env, monkeypatch):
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

            async def broken(database, property_id, timestamp):
                raise RuntimeError("synthetic failure")

            monkeypatch.setattr(public_index, "checked", broken)
            # Reads still answer; the listing stays hidden and keeps its mark.
            assert await listed(visitor) == []
            assert (await visitor.get(f"{ROOT}/{parent}")).status_code == 404
            assert await marks(auth_env, parent) >= 1


async def test_the_api_checks_changed_listings_in_the_background(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            assert (await decide(admin, parent)).status_code == 200
            assert not await shown_now(auth_env, parent)
            async with auth_env.client(**options(port), public_index_refresh_seconds=0.05):
                for _ in range(200):
                    if await shown_now(auth_env, parent):
                        break
                    await asyncio.sleep(0.05)
                assert await shown_now(auth_env, parent)
            assert await marks(auth_env, parent) == 0
