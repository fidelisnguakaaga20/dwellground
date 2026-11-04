import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.auth import User
from app.models.listing_details import ListingDetails
from app.models.publication import ListingPublicationEvent
from app.services import media
from app.services import publication as publication_service
from app.services import verification_finding as findings
from tests.auth.support import csrf, migrate, post
from tests.auth.test_assignment import assign, respond
from tests.auth.test_evidence_policy import record as record_policy
from tests.auth.test_evidence_policy import recorded_payload
from tests.auth.test_finding_review import decide as decide_finding
from tests.auth.test_finding_review import submitted
from tests.auth.test_geography import choose
from tests.auth.test_lifecycle import administrator
from tests.auth.test_listing_details import save_details
from tests.auth.test_media import runtime
from tests.auth.test_photo import upload as upload_photo
from tests.auth.test_pilot import approved_payload, setup_registry
from tests.auth.test_pilot import record as record_pilot
from tests.auth.test_property import ROOT as PROPERTIES
from tests.auth.test_property import write
from tests.auth.test_review import act, prepare_review
from tests.auth.test_verification_finding import OPTIONS as FINDING_OPTIONS
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/publication-decisions"


def options(port):
    return {**FINDING_OPTIONS, "media_clamav_port": port}


async def availability(owner, parent, state="available"):
    current = (await owner.get(f"{PROPERTIES}/{parent}/availability")).json()
    return await write(
        owner,
        f"/{parent}/availability",
        {
            "state": state,
            "expected_version": current["version"],
            "expected_property_version": current["property_version"],
            "expected_offer_version": current["offer_version"],
        },
    )


async def prepare(auth_env, owner, admin, verifier):
    """A submitted listing with coverage, processed photos and four accepted findings."""
    async with auth_env.client() as policy:
        _, region, area, second, _ = await setup_registry(auth_env, policy)
        assert (await record_policy(policy, recorded_payload())).status_code == 200
        pilot_result = await record_pilot(policy, approved_payload(region, [area, second]))
        assert pilot_result.status_code == 200, pilot_result.json()
    _, parent = await prepare_review(auth_env, owner)
    assert (await choose(owner, parent, area)).status_code == 200
    assert (await upload_photo(owner, parent)).status_code == 200
    assert await media.run_one(*runtime(owner))
    assert (await save_details(owner, parent)).status_code == 200
    async with auth_env.engine.begin() as db:
        await db.execute(
            update(User)
            .where(User.email == "owner@example.com")
            .values(phone_verified_at=datetime.now(UTC), verified_phone="+2348000000101")
        )
    assert (await availability(owner, parent)).status_code == 200
    submitted_review = await act(owner, parent)
    assert submitted_review.status_code == 200, submitted_review.status_code
    await administrator(auth_env, admin, "review-admin@example.com")
    await administrator(auth_env, verifier, "reviewer@example.com", "property_verifier")
    verifier_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
    assert (await assign(admin, parent, verifier_id)).status_code == 200
    assert (await respond(verifier, parent)).status_code == 200
    for category in findings.CATEGORIES:
        await submitted(verifier, parent, category)
        assert (await decide_finding(admin, parent, category)).status_code == 200
    return parent


def passed_without_outcome(event, timestamp):
    # Stand-in for positive findings, whose real computation is covered by the F21 tests.
    return event.action == "accepted" and timestamp < event.expires_at


async def view(client, parent):
    response = await client.get(f"{ROOT}/{parent}")
    assert response.status_code == 200, response.status_code
    return response.json()


async def decide(client, parent, decision="approve", current=None, **extra):
    current = current or await view(client, parent)
    body = {"expected_version": current["version"], "decision": decision, **extra}
    if decision == "approve":
        body |= {
            "expected_review_version": current["review_version"],
            "expected_context": current["context_digest"],
        }
    return await post(client, f"publication-decisions/{parent}/decide", body)


async def status(owner, parent):
    response = await owner.get(f"{PROPERTIES}/{parent}/publication")
    assert response.status_code == 200, response.status_code
    return response.json()


async def recovery(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        return await publication_service.recovery_findings(db)


def test_approval_capability_is_sole_role_administrator_only():
    assert "listings:approve" in permissions_for(["administrator"])
    for roles in (
        ["property_verifier"],
        ["privileged_administrator"],
        ["administrator", "property_verifier"],
        ["landlord"],
        ["tenant"],
        ["field_reporter"],
    ):
        assert "listings:approve" not in permissions_for(roles)


async def test_unestablished_checks_block_approval(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            assert (await owner.get(f"{ROOT}/{parent}")).status_code == 403
            assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 403
            assert (await admin.get(f"{ROOT}/{uuid.uuid4()}")).status_code == 404
            opened = await view(admin, parent)
            assert opened["state"] == "not_approved" and not opened["real_publication_enabled"]
            # Only the "checks" prerequisite is missing: no finding supports the listing.
            assert opened["approval_blockers"] == ["checks"] and not opened["can_approve"]
            assert (await decide(admin, parent, current=opened)).status_code == 409
            assert (
                await decide(admin, parent, "suspend", opened, suspend_reason="policy_breach")
            ).status_code == 409
            mine = await status(owner, parent)
            assert mine["state"] == "not_approved" and mine["reasons"] == ["not_approved"]
            assert "admin" not in str(mine) and "verifier" not in str(mine)
            # An unanswered amenity blocks approval even though submission allowed it.
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(ListingDetails)
                    .where(ListingDetails.property_id == uuid.UUID(parent))
                    .values(water_supply="unknown")
                )
            assert (await view(admin, parent))["approval_blockers"] == ["details", "checks"]


async def test_exact_version_approval_and_read_time_eligibility(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as other,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            # Reconfirming availability before approval no longer invalidates the checks.
            assert (await availability(owner, parent)).status_code == 200
            opened = await view(admin, parent)
            assert opened["approval_blockers"] == [] and opened["can_approve"]
            stale = {**opened, "context_digest": "0" * 64}
            assert (await decide(admin, parent, current=stale)).status_code == 409
            await administrator(auth_env, other, "other-approver@example.com")
            assert not (await view(other, parent))["can_approve"]
            assert (await decide(other, parent, current=opened)).status_code == 404
            approved = await decide(admin, parent, current=opened)
            assert approved.status_code == 200, approved.status_code
            assert approved.json()["state"] == "published" and approved.json()["can_suspend"]
            assert (await decide(admin, parent)).status_code == 409
            published = await status(owner, parent)
            assert published["state"] == "published" and published["reasons"] == []
            # Reconfirming availability keeps publication; rented removes it immediately.
            assert (await availability(owner, parent)).status_code == 200
            assert (await status(owner, parent))["state"] == "published"
            assert (await availability(owner, parent, "rented")).status_code == 200
            assert (await status(owner, parent))["reasons"] == ["availability"]
            assert (await availability(owner, parent)).status_code == 200
            assert (await status(owner, parent))["state"] == "published"
            # Expiry is enforced on reads without any job.
            later = datetime.now(UTC) + timedelta(days=200)
            monkeypatch.setattr(publication_service, "now", lambda: later)
            expired = await status(owner, parent)
            assert expired["state"] == "not_published"
            assert {"checks", "availability"} <= set(expired["reasons"])
            monkeypatch.undo()
            monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
            # Any owner edit removes the approved version from publication.
            current = (await owner.get(f"{PROPERTIES}/{parent}")).json()
            edited = await write(
                owner, f"/{parent}", {"expected_version": current["version"], "label": "Edited"}
            )
            assert edited.status_code == 200, edited.status_code
            after = await status(owner, parent)
            assert after["state"] == "not_published" and "changed" in after["reasons"]
            # Any administrator can suspend; reconfirming availability never overrides it.
            suspended = await decide(other, parent, "suspend", suspend_reason="report_under_review")
            assert suspended.status_code == 200, suspended.status_code
            assert (await status(owner, parent))["state"] == "suspended"
            assert (
                await decide(other, parent, "suspend", suspend_reason="policy_breach")
            ).status_code == 409
            # Re-approval needs a current review; the edit made the submitted one stale.
            blocked = await view(admin, parent)
            assert not blocked["can_approve"] and blocked["approval_blockers"] == ["review"]
            async with AsyncSession(auth_env.engine) as db:
                actions = (
                    await db.scalars(
                        select(ListingPublicationEvent.action).order_by(
                            ListingPublicationEvent.version
                        )
                    )
                ).all()
            assert list(actions) == ["approved", "suspended"]
            assert await recovery(auth_env) == 0


async def test_deactivated_owner_is_not_published(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            assert (await decide(admin, parent)).status_code == 200
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(User).where(User.email == "owner@example.com").values(status="suspended")
                )
            assert "owner" in (await view(admin, parent))["reasons"]


async def test_tampered_decision_blocks_reads_and_recovery(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            assert (await decide(admin, parent)).status_code == 200
            async with auth_env.engine.begin() as db:
                await db.execute(update(ListingPublicationEvent).values(property_version=99))
            assert (await admin.get(f"{ROOT}/{parent}")).status_code == 503
            mine = await status(owner, parent)
            assert mine["state"] == "not_published"
            assert mine["reasons"] == ["decision_unavailable"]
            assert await recovery(auth_env) == 1


async def test_concurrent_approvals_have_one_winner(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            current = await view(admin, parent)
            body = {
                "expected_version": 0,
                "decision": "approve",
                "expected_review_version": current["review_version"],
                "expected_context": current["context_digest"],
            }
            token = await csrf(admin)
            responses = await asyncio.wait_for(
                asyncio.gather(
                    *(
                        admin.post(
                            f"{ROOT}/{parent}/decide", json=body, headers={"X-CSRF-Token": token}
                        )
                        for _ in range(2)
                    )
                ),
                60,
            )
            assert sorted(row.status_code for row in responses) == [200, 409]
            assert await recovery(auth_env) == 0


async def test_normal_mode_is_disabled_but_owner_status_stays_private(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, "normal-approver@example.com")
        assert (await admin.get(f"{ROOT}/{uuid.uuid4()}")).status_code == 503


async def test_downgrade_refuses_retained_publication_history(auth_env, monkeypatch):
    monkeypatch.setattr(publication_service, "supports", passed_without_outcome)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
        ):
            parent = await prepare(auth_env, owner, admin, verifier)
            assert (await decide(admin, parent)).status_code == 200
    with pytest.raises(RuntimeError, match="retained publication history"):
        await migrate(auth_env.database_url, "downgrade", "0035_compensation")
