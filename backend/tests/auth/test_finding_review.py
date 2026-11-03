import asyncio
import uuid

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.verification_finding import VerificationFindingEvent
from app.services import verification_finding as findings
from tests.auth.support import csrf, migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_evidence_access import issue as issue_evidence
from tests.auth.test_evidence_access import prepare as prepare_media
from tests.auth.test_evidence_access import read as read_evidence
from tests.auth.test_lifecycle import administrator
from tests.auth.test_verification_finding import OPTIONS, action, expected, item, prepare, save
from tests.auth.test_verification_finding import view as verifier_view
from tests.auth.test_visit_finding import OPTIONS as VISIT_OPTIONS
from tests.auth.test_visit_finding import POSITIVE, viewed, visit_choice, visit_ready
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/finding-reviews"


async def review(client, parent):
    response = await client.get(f"{ROOT}/{parent}")
    assert response.status_code == 200, response.status_code
    return response.json()


async def decide(client, parent, category, decision="accept", current=None, **extra):
    current = current or await review(client, parent)
    return await post(
        client,
        f"finding-reviews/{parent}/{category}/decide",
        {**expected(current, category), "decision": decision, **extra},
    )


async def submitted(verifier, parent, category, **payload):
    assert (await save(verifier, parent, category, **payload)).status_code == 200
    assert (await action(verifier, parent, "submit", category)).status_code == 200


async def actions(auth_env, category):
    async with AsyncSession(auth_env.engine) as db:
        return list(
            (
                await db.scalars(
                    select(VerificationFindingEvent.action)
                    .where(VerificationFindingEvent.category == category)
                    .order_by(VerificationFindingEvent.version)
                )
            ).all()
        )


async def recovery(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        return await findings.recovery_findings(db)


def test_review_capability_is_sole_role_administrator_only():
    assert "verification_findings:review" in permissions_for(["administrator"])
    for roles in (
        ["property_verifier"],
        ["privileged_administrator"],
        ["administrator", "property_verifier"],
        ["administrator", "privileged_administrator"],
        ["field_reporter"],
        ["landlord"],
        ["tenant"],
        ["founder_private"],
    ):
        assert "verification_findings:review" not in permissions_for(roles)


async def test_accept_and_return_unestablished_findings_and_renew_after_return(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
        auth_env.client(**OPTIONS) as guest,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await guest.get(f"{ROOT}/{parent}")).status_code == 401
        assert (await owner.get(f"{ROOT}/{parent}")).status_code == 403
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 403
        assert (await admin.get(f"{ROOT}/{uuid.uuid4()}")).status_code == 404
        await submitted(verifier, parent, "identity")
        await submitted(verifier, parent, "letting_authority")
        assert (await save(verifier, parent, "photo_location")).status_code == 200
        opened = await review(admin, parent)
        assert not opened["publication_eligible"] and not opened["real_findings_enabled"]
        identity = item(opened, "identity")
        assert identity["can_accept"] and identity["can_return"]
        assert not identity["source_read_required"]
        draft = item(opened, "photo_location")
        assert not draft["can_accept"] and not draft["can_return"]
        assert (await decide(admin, parent, "photo_location")).status_code == 409
        assert (await decide(admin, parent, "identity", "return")).status_code == 422
        assert (
            await decide(admin, parent, "identity", return_reason="wrong_source")
        ).status_code == 422
        accepted = await decide(admin, parent, "identity")
        assert accepted.status_code == 200, accepted.status_code
        row = item(accepted.json(), "identity")
        assert row["review_result"] == "accepted" and row["effective_state"] == "accepted"
        assert not row["check_passed"] and not row["check_failed"]
        assert not row["can_accept"] and not row["can_return"]
        assert (await decide(admin, parent, "identity", current=opened)).status_code == 409
        returned = await decide(
            admin, parent, "letting_authority", "return", return_reason="new_visit_needed"
        )
        assert returned.status_code == 200
        mine = await verifier_view(verifier, parent)
        assert item(mine, "identity")["review_result"] == "accepted"
        authority = item(mine, "letting_authority")
        assert authority["review_result"] == "returned"
        assert authority["return_reason"] == "new_visit_needed"
        assert authority["can_save"] and not authority["can_withdraw"]
        assert (await action(verifier, parent, "withdraw", "identity")).status_code == 409
        renewed = await save(verifier, parent, "letting_authority")
        assert renewed.status_code == 200
        assert item(renewed.json(), "letting_authority")["review_result"] == "unreviewed"
        assert await actions(auth_env, "letting_authority") == [
            "draft",
            "submitted",
            "returned",
            "draft",
        ]
        assert "verifier_id" not in str(opened) and "example.com" not in str(opened)
        assert await recovery(auth_env) == 0


async def test_only_the_assigning_administrator_reviews(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
        auth_env.client(**OPTIONS) as other,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await submitted(verifier, parent, "identity")
        await administrator(auth_env, other, "other-reviewer@example.com", "administrator")
        assert (await other.get(f"{ROOT}/{parent}")).status_code == 404
        current = await review(admin, parent)
        assert (await decide(other, parent, "identity", current=current)).status_code == 404
        assert await actions(auth_env, "identity") == ["draft", "submitted"]


async def test_positive_visit_acceptance_needs_the_administrators_own_read(auth_env, monkeypatch):
    async with (
        auth_env.client(**VISIT_OPTIONS) as owner,
        auth_env.client(**VISIT_OPTIONS) as admin,
        auth_env.client(**VISIT_OPTIONS) as verifier,
    ):
        parent = await visit_ready(auth_env, owner, admin, verifier, monkeypatch)
        resource = await visit_choice(verifier, parent)
        await viewed(verifier, parent)
        await submitted(verifier, parent, "property_visit", **POSITIVE, resource_id=resource)
        opened = item(await review(admin, parent), "property_visit")
        assert opened["source_read_required"] and not opened["source_read"]
        assert not opened["can_accept"] and opened["can_return"]
        assert (await decide(admin, parent, "property_visit")).status_code == 409
        grant = await viewed(admin, parent)
        ready = item(await review(admin, parent), "property_visit")
        assert ready["source_read"] and ready["can_accept"]
        accepted = await decide(admin, parent, "property_visit")
        assert accepted.status_code == 200, accepted.status_code
        row = item(accepted.json(), "property_visit")
        assert row["check_passed"] and row["review_result"] == "accepted"
        assert not accepted.json()["publication_eligible"]
        assert item(await verifier_view(verifier, parent), "property_visit")["check_passed"]
        async with AsyncSession(auth_env.engine) as db:
            last = await db.scalar(
                select(VerificationFindingEvent).order_by(VerificationFindingEvent.version.desc())
            )
            assert last.action == "accepted" and last.review_visit_grant_id == uuid.UUID(grant)
            assert last.review_grant_id is None and last.return_reason is None
        assert await recovery(auth_env) == 0


async def test_accepted_conflict_is_a_failed_check_and_needs_matching_evidence(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare_media(auth_env, owner, admin, verifier)
            resource = item(await verifier_view(verifier, parent), "identity")["choices"][0]["id"]
            grant = (await issue_evidence(verifier, parent, "identity")).json()["id"]
            assert (await read_evidence(verifier, grant)).status_code == 200
            await submitted(
                verifier,
                parent,
                "identity",
                outcome="inconsistent",
                reason="evidence_conflict",
                resource_id=resource,
                attested=True,
            )
            assert not item(await review(admin, parent), "identity")["can_accept"]
            # A read of a different category's source does not count for identity.
            other = await issue_evidence(admin, parent, "photo_review")
            assert other.status_code == 200, other.status_code
            assert (await read_evidence(admin, other.json()["id"])).status_code == 200
            assert not item(await review(admin, parent), "identity")["can_accept"]
            own = (await issue_evidence(admin, parent, "identity")).json()["id"]
            assert (await read_evidence(admin, own)).status_code == 200
            accepted = await decide(admin, parent, "identity")
            assert accepted.status_code == 200, accepted.status_code
            row = item(accepted.json(), "identity")
            assert row["check_failed"] and not row["check_passed"]
            assert await recovery(auth_env) == 0


async def test_duty_cancellation_cancels_accepted_results_and_keeps_history(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await submitted(verifier, parent, "identity")
        assert (await decide(admin, parent, "identity")).status_code == 200
        assert (await cancel(admin, parent)).status_code == 200
        assert await actions(auth_env, "identity") == [
            "draft",
            "submitted",
            "accepted",
            "cancelled",
        ]
        assert await recovery(auth_env) == 0


async def test_tampered_review_blocks_reads_and_recovery(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await submitted(verifier, parent, "identity")
        assert (
            await decide(admin, parent, "identity", "return", return_reason="source_unclear")
        ).status_code == 200
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(VerificationFindingEvent)
                .where(VerificationFindingEvent.action == "returned")
                .values(return_reason="wrong_source")
            )
        assert (await admin.get(f"{ROOT}/{parent}")).status_code == 503
        assert (
            await verifier.get(f"/api/v1/auth/verification-findings/{parent}")
        ).status_code == 503
        assert await recovery(auth_env) == 1


async def test_concurrent_accept_and_withdraw_have_one_winner(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await submitted(verifier, parent, "identity")
        current = await review(admin, parent)
        admin_token, verifier_token = await csrf(admin), await csrf(verifier)
        responses = await asyncio.wait_for(
            asyncio.gather(
                admin.post(
                    f"{ROOT}/{parent}/identity/decide",
                    json={**expected(current, "identity"), "decision": "accept"},
                    headers={"X-CSRF-Token": admin_token},
                ),
                verifier.post(
                    f"/api/v1/auth/verification-findings/{parent}/identity/withdraw",
                    json=expected(current, "identity"),
                    headers={"X-CSRF-Token": verifier_token},
                ),
            ),
            60,
        )
        assert sorted(row.status_code for row in responses) == [200, 409]
        assert len(await actions(auth_env, "identity")) == 3
        assert await recovery(auth_env) == 0


async def test_downgrade_refuses_retained_review_history(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await submitted(verifier, parent, "identity")
        assert (await decide(admin, parent, "identity")).status_code == 200
    with pytest.raises(RuntimeError, match="retained finding review history"):
        await migrate(auth_env.database_url, "downgrade", "0033_visit_findings")
    assert await actions(auth_env, "identity") == ["draft", "submitted", "accepted"]
