"""Second F29 delivery, step 2: scheduled file deletion and listing retirement (decision 155)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.models.evidence import EvidenceDocument
from app.models.photo import PropertyPhoto
from app.models.property import Property
from app.models.publication import ListingPublicationEvent
from app.models.rejection import ReviewRejection
from app.models.rental import RentalOffer
from app.models.retention import MediaErasure, PropertyRetirement
from app.models.review import ListingReview
from app.models.saved_listing import SavedListing
from app.services import evidence, retention
from app.services import media_recovery as recovery
from app.services.evidence_render import run_one as render_document
from app.services.evidence_scan import run_one as scan_document
from tests.auth.support import migrate
from tests.auth.test_enquiry import ask, published, tenant
from tests.auth.test_evidence import prepare as evidence_owner
from tests.auth.test_evidence import upload
from tests.auth.test_media import runtime
from tests.auth.test_photo import upload as upload_photo
from tests.auth.test_property import ROOT, create, write
from tests.auth.test_public_listing import change
from tests.auth.test_publication import options
from tests.auth.test_rejection import reject
from tests.auth.test_report import file, moderate
from tests.auth.test_retention import age_property, factory
from tests.auth.test_triage import prepare as submitted
from tests.media_scanner_fixture import synthetic_scanner
from tests.photo_fixtures import picture

pytestmark = pytest.mark.integration


async def due(auth_env, moment=None):
    async with factory(auth_env)() as database:
        return await retention.due(database, moment)


async def references(auth_env):
    async with auth_env.engine.connect() as connection:
        return await recovery.media_references(connection)


async def erasures(auth_env, category=None):
    async with factory(auth_env)() as db:
        statement = select(MediaErasure.path)
        if category:
            statement = statement.where(MediaErasure.category == category)
        return set((await db.scalars(statement)).all())


def location(auth_env, path):
    kind, name = path.split("/", 1)
    folders = {
        "originals": "photos",
        "derivatives": "derivatives",
        "evidence": "evidence",
        "evidence_derivatives": "evidence-derivatives",
    }
    return auth_env.mailbox / folders[kind] / name


async def drain(job, client):
    for _ in range(10):
        if not await job(*runtime(client)):
            return


async def test_evidence_files_go_after_the_period_and_recovery_tells_deletion_from_damage(
    auth_env,
):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent = await evidence_owner(auth_env, owner)
            kept = (await upload(owner, parent)).json()
            gone = (
                await upload(owner, parent, content=picture(), purpose="letting_authority")
            ).json()
            await drain(scan_document, owner)
            await drain(render_document, owner)
            removed = await write(
                owner, f"/{parent}/evidence/{gone['id']}/remove", {"expected_version": 1}
            )
            assert removed.status_code == 200
            settings = runtime(owner)[1]
            original = f"evidence/{uuid.UUID(gone['id']).hex}.quarantine"
            pages = [p for p in await references(auth_env) if p.startswith("evidence_derivatives/")]
            assert pages and location(auth_env, original).is_file()

            async def withdrawn(days):
                async with auth_env.engine.begin() as db:
                    await db.execute(
                        update(EvidenceDocument)
                        .where(EvidenceDocument.id == uuid.UUID(gone["id"]))
                        .values(withdrawn_at=datetime.now(UTC) - timedelta(days=days))
                    )

            # The bound synthetic policy keeps raw files for 7 days, shorter than 90.
            await withdrawn(6)
            assert (await due(auth_env))["evidence"] == 0
            assert await retention.erase_evidence_files(factory(auth_env), settings) == 0
            await withdrawn(8)
            assert (await due(auth_env))["evidence"] == 1
            # Without a shorter policy the schedule's 90 days apply, never longer.
            async with factory(auth_env)() as db:
                now = datetime.now(UTC)
                assert await retention.due_documents(db, now, {}) == []
                later = await retention.due_documents(db, now + timedelta(days=83), {})
                assert [row.id for row in later] == [uuid.UUID(gone["id"])]
            assert await retention.erase_evidence_files(factory(auth_env), settings) == 1
            assert await retention.erase_evidence_files(factory(auth_env), settings) == 0

            erased = await erasures(auth_env, "evidence")
            gone_pages = erased - {original}
            assert original in erased and gone_pages and gone_pages <= set(pages)
            assert not any(location(auth_env, path).exists() for path in erased)
            # The quarantined document without a decision keeps its file.
            assert location(auth_env, f"evidence/{uuid.UUID(kept['id']).hex}.quarantine").is_file()
            async with factory(auth_env)() as db:
                row = await db.get(EvidenceDocument, uuid.UUID(gone["id"]))
                assert row.state == "removed" and len(row.content_digest) == 64
            async with factory(auth_env)() as db:
                assert await evidence.history_findings(db) == 0
            assert (await owner.get(f"{ROOT}/{parent}/evidence")).status_code == 200

            # Recovery treats recorded deletions as expected, not as missing files.
            current = await references(auth_env)
            assert not erased & set(current)
            recovery.inventory_media(settings, current)
            # A deletion record that does not match its file record is refused.
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(MediaErasure)
                    .where(MediaErasure.path == original)
                    .values(content_digest="0" * 64)
                )
            with pytest.raises(ValueError):
                await references(auth_env)
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(MediaErasure)
                    .where(MediaErasure.path == original)
                    .values(content_digest=row.content_digest)
                )
            # A deletion that committed but whose file removal did not finish is swept.
            location(auth_env, original).write_bytes(b"synthetic leftover")
            assert await retention.sweep_erased_files(factory(auth_env), settings) == 1
            assert not location(auth_env, original).exists()


async def test_ended_listings_are_retired_after_two_years_unless_a_report_is_open(
    auth_env, monkeypatch
):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            assert (await ask(renter, parent)).status_code == 200
            assert (await change(renter, "PUT", parent)).status_code == 204
            filed = await file(renter, "listing", parent, note="Private reporter note")
            assert filed.status_code == 200
            report_id = filed.json()["id"]
            version = (await owner.get(f"{ROOT}/{parent}")).json()["version"]
            archived = await write(owner, f"/{parent}/archive", {"expected_version": version})
            assert archived.status_code == 200
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(Property)
                    .where(Property.id == uuid.UUID(parent))
                    .values(archived_at=datetime.now(UTC) - timedelta(days=731))
                )
                approvals = await db.scalar(
                    select(func.count()).select_from(ListingPublicationEvent)
                )
            # An open report holds everything about the listing.
            assert (await due(auth_env))["listings"] == 0
            assert (await moderate(admin, report_id, "claim", 1)).status_code == 200
            resolved = await moderate(admin, report_id, "resolve", 2, resolution="no_breach_found")
            assert resolved.status_code == 200
            assert (await due(auth_env))["listings"] == 1
            settings = runtime(owner)[1]
            photos = {
                p
                for p in await references(auth_env)
                if p.split("/")[0] in ("originals", "derivatives")
            }
            assert photos and all(location(auth_env, p).is_file() for p in photos)
            assert await retention.retire_due(factory(auth_env), settings) == 1
            assert await retention.retire_due(factory(auth_env), settings) == 0

            async with factory(auth_env)() as db:
                record = await db.get(Property, uuid.UUID(parent))
                assert record.label == retention.RETIRED_LABEL
                assert record.private_address is None and record.description is None
                retired = await db.get(PropertyRetirement, uuid.UUID(parent))
                assert retired.rule == "listings"
                assert (
                    await db.scalar(select(func.count()).select_from(ListingPublicationEvent))
                    == approvals
                )
                assert await db.scalar(select(func.count()).select_from(SavedListing)) == 0
            assert await erasures(auth_env, "listing_photos") == photos
            assert not any(location(auth_env, p).exists() for p in photos)
            [item] = (await renter.get("/api/v1/auth/enquiries")).json()["items"]
            thread = (await renter.get(f"/api/v1/auth/enquiries/{item['id']}")).json()
            assert thread["messages"] and all(
                message["body"] == retention.ENDED_MESSAGE for message in thread["messages"]
            )
            assert (await renter.get(f"/api/v1/listings/{parent}")).status_code == 404
            recovery.inventory_media(settings, await references(auth_env))
            # The reporter still sees the outcome of their report.
            [mine] = (await renter.get("/api/v1/auth/reports")).json()["items"]
            assert mine["resolution"] == "no_breach_found"


async def test_rejected_applications_and_linked_drafts_retire_after_a_year(auth_env):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await submitted(auth_env, owner, admin)
        assert (await reject(admin, parent)).status_code == 200
        draft = (await create(owner, label="Synthetic Flat C")).json()["id"]
        assert (await upload_photo(owner, draft)).status_code == 200
        await age_property(auth_env, parent, 400)
        await age_property(auth_env, draft, 366)

        async def rejected_days(days):
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(ReviewRejection)
                    .where(ReviewRejection.property_id == uuid.UUID(parent))
                    .values(created_at=datetime.now(UTC) - timedelta(days=days))
                )

        await rejected_days(364)
        counts = await due(auth_env)
        assert counts["rejected"] == 0 and counts["drafts_retired"] == 1
        assert counts["drafts"] == 0  # the photo is a link, so it is retired, not deleted
        await rejected_days(366)
        assert (await due(auth_env))["rejected"] == 1
        settings = auth_env.settings()
        [photo] = [p for p in await references(auth_env) if p.startswith("originals/")]
        assert location(auth_env, photo).is_file()
        assert await retention.retire_due(factory(auth_env), settings) == 2
        assert await retention.retire_due(factory(auth_env), settings) == 0

        async with factory(auth_env)() as db:
            for property_id, rule in ((parent, "rejected"), (draft, "drafts")):
                record = await db.get(Property, uuid.UUID(property_id))
                assert record.state == "archived" and record.label == retention.RETIRED_LABEL
                assert record.private_address is None
                assert (await db.get(PropertyRetirement, uuid.UUID(property_id))).rule == rule
            # The decision stays as the minimal outcome; the review is closed.
            assert await db.scalar(select(func.count()).select_from(ReviewRejection)) == 1
            assert (await db.get(ListingReview, uuid.UUID(parent))).state == "archived"
            offers = (await db.scalars(select(RentalOffer.state))).all()
            assert offers and set(offers) == {"archived"}
            states = (await db.scalars(select(PropertyPhoto.state))).all()
            assert states == ["withdrawn"]
        assert await erasures(auth_env, "listing_photos") == {photo}
        assert not location(auth_env, photo).exists()
        recovery.inventory_media(settings, await references(auth_env))
        # The owner still sees both records, archived and emptied.
        labels = {item["label"] for item in (await owner.get(ROOT)).json()["items"]}
        assert labels <= {retention.RETIRED_LABEL}
        # Deletion records cannot be rolled away, and the schema matches the models.
        with pytest.raises(RuntimeError, match="Refusing to delete retained retention history"):
            await migrate(auth_env.database_url, "downgrade", "0043_privacy")
        await migrate(auth_env.database_url, "check")
