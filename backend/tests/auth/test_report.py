import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.permissions import permissions_for
from app.models.auth import User
from app.models.report import UserReportEvent
from app.models.viewing import Viewing
from app.services import report as report_service
from tests.auth.support import post
from tests.auth.test_enquiry import ask, published, tenant
from tests.auth.test_publication import options
from tests.auth.test_viewing import request as request_viewing
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth"
EMAILS = ("tenant@example.com", "owner@example.com", "other@example.com")


async def file(client, subject, subject_id, reason="false_availability", note="", request_id=None):
    return await post(
        client,
        "reports",
        {
            "request_id": request_id or str(uuid.uuid4()),
            "subject": subject,
            "subject_id": subject_id,
            "reason": reason,
            "note": note,
        },
    )


async def moderate(client, report_id, action, version, **extra):
    return await post(
        client, f"moderation/reports/{report_id}/{action}", {"expected_version": version, **extra}
    )


async def outcome(client, context, context_id, rented, version):
    return await post(
        client,
        "outcomes",
        {
            "context": context,
            "context_id": context_id,
            "rented": rented,
            "expected_version": version,
        },
    )


async def verify_owner_email(auth_env):
    async with auth_env.engine.begin() as db:
        await db.execute(
            update(User)
            .where(User.email == "owner@example.com")
            .values(email_verified_at=datetime.now(UTC))
        )


async def test_listing_reports_stay_private_and_lead_to_prompt_suspension(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as guest,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            await verify_owner_email(auth_env)
            assert (await file(guest, "listing", parent)).status_code == 401
            assert (await file(admin, "listing", parent)).status_code == 403  # staff never file
            assert (await file(owner, "listing", parent)).status_code == 409  # their own listing
            assert (await file(renter, "listing", str(uuid.uuid4()))).status_code == 404
            refused = await file(renter, "listing", parent, note="Call me on 08012345678")
            assert refused.status_code == 422
            request_id = str(uuid.uuid4())
            filed = await file(
                renter,
                "listing",
                parent,
                reason="suspicious_payment",
                note="Asked for a deposit before any viewing.",
                request_id=request_id,
            )
            assert filed.status_code == 200, filed.json()
            report = filed.json()
            assert report["state"] == "open" and report["resolution"] is None
            # A lost response retried with the same request id returns the same report.
            again = await file(renter, "listing", parent, request_id=request_id)
            assert again.json()["id"] == report["id"]
            assert (await file(renter, "listing", parent)).status_code == 409  # one active
            # The reported owner never sees the report or who filed it.
            assert (await owner.get(f"{ROOT}/reports")).json() == {"items": []}
            assert (await renter.get(f"{ROOT}/moderation/reports")).status_code == 403
            assert (await guest.get(f"{ROOT}/moderation/reports")).status_code == 401
            [case] = (await admin.get(f"{ROOT}/moderation/reports")).json()["items"]
            assert case["id"] == report["id"] and case["reported_role"] == "owner"
            assert case["publication_state"] == "published" and case["claimed"] is False
            assert case["other_open_on_listing"] == 0 and case["other_open_on_person"] == 0
            queue_text = (await admin.get(f"{ROOT}/moderation/reports")).text
            for value in (*EMAILS, "+2348000000202", "+2348000000101"):
                assert value not in queue_text
            # Only the administrator who took the case can act on it.
            assert (
                await moderate(admin, case["id"], "resolve", 1, resolution="no_breach_found")
            ).status_code == 409
            claims = await asyncio.gather(
                moderate(admin, case["id"], "claim", 1), moderate(admin, case["id"], "claim", 1)
            )
            assert sorted(result.status_code for result in claims) == [200, 409]
            claimed = (await admin.get(f"{ROOT}/moderation/reports")).json()["items"][0]
            assert claimed["state"] == "reviewing" and claimed["assigned_to_me"] is True
            stale = await moderate(admin, case["id"], "suspend-listing", 1, reason="policy_breach")
            assert stale.status_code == 409
            suspended = await moderate(
                admin, case["id"], "suspend-listing", 2, reason="report_under_review"
            )
            assert suspended.status_code == 200, suspended.json()
            assert suspended.json()["publication_state"] == "suspended"
            assert (await guest.get(f"/api/v1/listings/{parent}")).status_code == 404
            status = (await owner.get(f"/api/v1/landlord/properties/{parent}/publication")).json()
            assert status["state"] == "suspended"
            assert status["suspend_reason"] == "report_under_review"
            again = await moderate(admin, case["id"], "suspend-listing", 3, reason="policy_breach")
            assert again.status_code == 409  # already suspended
            resolved = await moderate(
                admin,
                case["id"],
                "resolve",
                3,
                resolution="action_taken",
                staff_note="Listing suspended pending owner contact.",
            )
            assert resolved.status_code == 200 and resolved.json()["state"] == "resolved"
            actions = [event["action"] for event in resolved.json()["events"]]
            assert actions == ["filed", "claimed", "suspended_listing", "resolved"]
            # The reporter sees the outcome but never the staff note.
            [mine] = (await renter.get(f"{ROOT}/reports")).json()["items"]
            assert mine["state"] == "resolved" and mine["resolution"] == "action_taken"
            assert "staff_note" not in mine and "pending owner contact" not in str(mine)
            assert (await admin.get(f"{ROOT}/moderation/reports")).json() == {"items": []}
            closed = (await admin.get(f"{ROOT}/moderation/reports?closed=true")).json()
            assert [item["id"] for item in closed["items"]] == [report["id"]]
            # A suspended listing the reporter never dealt with can no longer be reported.
            assert (await file(renter, "listing", parent)).status_code == 404


async def test_person_reports_withdrawal_and_daily_cap(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as other,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            await tenant(auth_env, other, "other@example.com", "+2348000000303")
            await verify_owner_email(auth_env)
            enquiry = (await ask(renter, parent)).json()["id"]
            # Someone outside the enquiry cannot report it.
            assert (await file(other, "enquiry", enquiry)).status_code == 404
            filed = await file(owner, "enquiry", enquiry, reason="abusive_conduct")
            assert filed.status_code == 200, filed.json()
            report = filed.json()
            assert report["subject"] == "enquiry"
            # The reported tenant sees nothing.
            assert (await renter.get(f"{ROOT}/reports")).json() == {"items": []}
            [case] = (await admin.get(f"{ROOT}/moderation/reports")).json()["items"]
            assert case["reported_role"] == "tenant"
            withdrawn = await post(
                owner, f"reports/{report['id']}/withdraw", {"expected_version": 1}
            )
            assert withdrawn.status_code == 200 and withdrawn.json()["state"] == "withdrawn"
            again = await post(owner, f"reports/{report['id']}/withdraw", {"expected_version": 2})
            assert again.status_code == 409
            foreign = await post(
                renter, f"reports/{report['id']}/withdraw", {"expected_version": 2}
            )
            assert foreign.status_code == 404
            async with auth_env.engine.connect() as db:
                events = await db.scalar(
                    select(func.count())
                    .select_from(UserReportEvent)
                    .where(UserReportEvent.report_id == uuid.UUID(report["id"]))
                )
                assert events == 2
            # An unconfirmed email address cannot file.
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(User)
                    .where(User.email == "other@example.com")
                    .values(email_verified_at=None)
                )
            assert (await file(other, "listing", parent)).status_code == 403
            # The daily cap counts withdrawn reports too.
            monkeypatch.setattr(report_service, "DAILY_REPORTS", 1)
            assert (await file(owner, "enquiry", enquiry)).status_code == 429
            assert (
                await file(renter, "enquiry", enquiry, reason="unsafe_viewing")
            ).status_code == 200


async def test_rental_outcomes_are_labelled_and_lock_after_review(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as other,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            await tenant(auth_env, other, "other@example.com", "+2348000000303")
            enquiry = (await ask(renter, parent)).json()["id"]
            path = f"{ROOT}/outcomes/enquiry/{enquiry}"
            # An enquiry never counts as a rental by itself.
            start = (await renter.get(path)).json()
            assert start["label"] == "not_reported" and start["version"] == 0
            assert (await other.get(path)).status_code == 404
            assert (await outcome(other, "enquiry", enquiry, True, 0)).status_code == 404
            reported = await outcome(renter, "enquiry", enquiry, True, 0)
            assert reported.status_code == 200, reported.json()
            assert reported.json()["label"] == "tenant_reported" and reported.json()["version"] == 1
            assert (await outcome(renter, "enquiry", enquiry, True, 0)).status_code == 409  # stale
            seen = (await owner.get(path)).json()
            assert seen["label"] == "tenant_reported" and seen["i_reported"] is False
            both = await outcome(owner, "enquiry", enquiry, True, 1)
            assert both.json()["label"] == "confirmed_by_both" and both.json()["version"] == 2
            # Repeating the same answer changes nothing.
            assert (await outcome(owner, "enquiry", enquiry, True, 2)).json()["version"] == 2
            assert (await renter.get(f"{ROOT}/moderation/outcomes")).status_code == 403
            [item] = (await admin.get(f"{ROOT}/moderation/outcomes")).json()["items"]
            assert item["label"] == "confirmed_by_both"
            retracted = await outcome(renter, "enquiry", enquiry, False, 2)
            assert retracted.json()["label"] == "owner_reported"
            stale = await post(
                admin,
                f"moderation/outcomes/{item['id']}/review",
                {"expected_version": 2, "confirmed": True},
            )
            assert stale.status_code == 409
            reviewed = await post(
                admin,
                f"moderation/outcomes/{item['id']}/review",
                {"expected_version": 3, "confirmed": True},
            )
            assert reviewed.status_code == 200 and reviewed.json() == {"items": []}
            final = (await renter.get(path)).json()
            assert final["label"] == "reviewed_confirmed" and final["locked"] is True
            assert (await outcome(renter, "enquiry", enquiry, True, 4)).status_code == 409


async def test_viewing_feedback_is_private_and_follows_a_recorded_viewing(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch, share=False)
            await tenant(auth_env, renter)
            viewing = (await request_viewing(renter, parent)).json()["id"]
            path = f"{ROOT}/viewings/{viewing}/feedback"
            assert (await renter.get(path)).json() == {"mine": None, "can_give": False}
            early = await post(renter, f"viewings/{viewing}/feedback", {"rating": 4})
            assert early.status_code == 409
            starts_at = datetime.now(UTC) - timedelta(days=1)
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(Viewing)
                    .where(Viewing.id == uuid.UUID(viewing))
                    .values(state="completed", closed_by="tenant", starts_at=starts_at)
                )
            assert (await renter.get(path)).json()["can_give"] is True
            bad = await post(renter, f"viewings/{viewing}/feedback", {"rating": 6})
            assert bad.status_code == 422
            leaked = await post(
                renter, f"viewings/{viewing}/feedback", {"rating": 2, "comment": "a@b.com"}
            )
            assert leaked.status_code == 422
            given = await post(
                renter,
                f"viewings/{viewing}/feedback",
                {"rating": 4, "comment": "Owner was on time and helpful."},
            )
            assert given.status_code == 200, given.json()
            assert given.json()["mine"]["rating"] == 4 and given.json()["can_give"] is False
            again = await post(renter, f"viewings/{viewing}/feedback", {"rating": 5})
            assert again.status_code == 409
            # The other side never sees it; there are no public ratings.
            assert (await owner.get(path)).json() == {"mine": None, "can_give": True}
            assert "helpful" not in (await owner.get(f"{ROOT}/viewings/{viewing}")).text
            listing = (await renter.get(f"/api/v1/listings/{parent}")).text
            assert "helpful" not in listing and "rating" not in listing
            late = starts_at + report_service.FEEDBACK_WINDOW + timedelta(minutes=1)
            monkeypatch.setattr(report_service, "utc_now", lambda: late)
            assert (
                await post(owner, f"viewings/{viewing}/feedback", {"rating": 3})
            ).status_code == 409
            assert (await renter.get(f"{ROOT}/moderation/feedback")).status_code == 403
            [item] = (await admin.get(f"{ROOT}/moderation/feedback")).json()["items"]
            assert item["author"] == "tenant" and item["rating"] == 4


async def test_report_writes_are_rate_limited(auth_env):
    async with auth_env.client(report_write_limit=2) as renter:
        await tenant(auth_env, renter)
        for _ in range(2):
            assert (await file(renter, "listing", str(uuid.uuid4()))).status_code == 404
        assert (await file(renter, "listing", str(uuid.uuid4()))).status_code == 429


def test_only_sole_administrators_moderate_reports():
    assert "reports:moderate" in permissions_for(["administrator"])
    for roles in (
        ["tenant"],
        ["landlord"],
        ["privileged_administrator"],
        ["administrator", "privileged_administrator"],
        ["property_verifier"],
    ):
        assert "reports:moderate" not in permissions_for(roles)
