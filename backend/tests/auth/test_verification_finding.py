import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuthSession
from app.models.verification_finding import VerificationFindingEvent
from app.services import verification_finding as findings
from tests.auth.support import csrf, migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_evidence_access import OPTIONS as ACCESS_OPTIONS
from tests.auth.test_evidence_access import issue
from tests.auth.test_evidence_access import prepare as prepare_media
from tests.auth.test_evidence_access import read as read_image
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_field_visit import ready
from tests.auth.test_lifecycle import administrator
from tests.auth.test_property import write
from tests.auth.test_review import act
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
OPTIONS = {**ACCESS_OPTIONS, "field_visits_synthetic": True, "field_findings_synthetic": True}
ROOT = "/api/v1/auth/verification-findings"


async def prepare(auth_env, owner, admin, verifier):
    async with auth_env.client() as policy:
        await administrator(
            auth_env, policy, "finding-policy@example.com", "privileged_administrator"
        )
        assert (await record(policy, recorded_payload())).status_code == 200
    return await ready(auth_env, owner, admin, verifier)


async def view(client, parent):
    response = await client.get(f"{ROOT}/{parent}")
    assert response.status_code == 200, response.status_code
    return response.json()


def item(view, category):
    return next(row for row in view["items"] if row["category"] == category)


def expected(view, category):
    return {
        "expected_version": item(view, category)["version"],
        "expected_assignment_version": view["assignment_version"],
        "expected_review_version": view["review_version"],
        "expected_context": view["context_digest"],
    }


async def save(client, parent, category="identity", current=None, **extra):
    current = current or await view(client, parent)
    return await post(
        client,
        f"verification-findings/{parent}/{category}/save",
        {
            **expected(current, category),
            "outcome": "not_established",
            "reason": "evidence_missing",
            **extra,
        },
    )


async def action(client, parent, action, category="identity", current=None):
    current = current or await view(client, parent)
    return await post(
        client, f"verification-findings/{parent}/{category}/{action}", expected(current, category)
    )


async def test_independent_missing_evidence_findings_submit_withdraw_and_remain_unreviewed(
    auth_env,
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        opened = await view(verifier, parent)
        assert len(opened["items"]) == 4 and all(row["version"] == 0 for row in opened["items"])
        for category in findings.CATEGORIES:
            assert (await save(verifier, parent, category)).status_code == 200
            result = await action(verifier, parent, "submit", category)
            assert result.status_code == 200
            row = item(result.json(), category)
            assert (
                row["state"] == "submitted"
                and row["review_result"] == "unreviewed"
                and not row["check_passed"]
            )
            assert (
                not result.json()["publication_eligible"]
                and not result.json()["real_findings_enabled"]
            )
            assert (await save(verifier, parent, category)).status_code == 409
            assert (await action(verifier, parent, "withdraw", category)).status_code == 200
        for private in (
            "owner@example.com",
            "verifier_id",
            "owner_id",
            "grant_id",
            "private_address",
            "policy_digest",
            "file_path",
        ):
            assert private not in str(opened)
        async with AsyncSession(auth_env.engine) as db:
            assert await findings.recovery_findings(db) == 0
            assert await db.scalar(select(func.count()).select_from(VerificationFindingEvent)) == 12


async def test_mode_roles_unknown_property_and_csrf_boundaries(auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
        auth_env.client() as anonymous,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 503
        assert (await admin.get(f"{ROOT}/{parent}")).status_code == 403
        assert (await owner.get(f"{ROOT}/{parent}")).status_code == 403
        assert (await anonymous.get(f"{ROOT}/{parent}")).status_code == 401
    async with auth_env.client(**OPTIONS) as client:
        assert (await client.get(f"{ROOT}/{uuid.uuid4()}")).status_code == 401


@pytest.mark.parametrize(
    "source_category,category",
    [
        ("identity", "identity"),
        ("letting_authority", "letting_authority"),
        ("photo_review", "photo_location"),
    ],
)
async def test_real_prepared_sources_need_recent_read_and_attestation_even_after_revocation(
    auth_env, source_category, category
):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare_media(auth_env, owner, admin, verifier)
            opened = await view(verifier, parent)
            resource = item(opened, category)["choices"][0]["id"]
            payload = {
                "outcome": "supports_review",
                "reason": "review_observation",
                "resource_id": resource,
                "attested": True,
            }
            assert (await save(verifier, parent, category, **payload)).status_code == 409
            grant = (await issue(verifier, parent, source_category)).json()["id"]
            assert (await read_image(verifier, grant)).status_code == 200
            assert (
                await post(verifier, f"evidence-access/grants/{grant}/revoke", {})
            ).status_code == 200
            assert (await read_image(verifier, grant)).status_code == 409
            assert (
                await save(verifier, parent, category, **{**payload, "attested": False})
            ).status_code == 422
            result = await save(verifier, parent, category, **payload)
            assert result.status_code == 200
            snapshot = item(result.json(), category)
            assert snapshot["resource_id"] == resource and snapshot["can_submit"]
            result = await action(verifier, parent, "submit", category)
            assert (
                result.status_code == 200
                and item(result.json(), category)["observed_at"] == snapshot["observed_at"]
            )
            assert item(result.json(), category)["expires_at"] == snapshot["expires_at"]
            async with AsyncSession(auth_env.engine) as db:
                assert await findings.recovery_findings(db) == 0


async def test_another_session_read_cannot_support_a_finding(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare_media(auth_env, owner, admin, verifier)
            resource = item(await view(verifier, parent), "identity")["choices"][0]["id"]
            grant_id = (await issue(verifier, parent)).json()["id"]
            assert (await read_image(verifier, grant_id)).status_code == 200
            from app.models.evidence_access import EvidenceAccessGrant

            async with AsyncSession(auth_env.engine) as db, db.begin():
                grant = await db.get(EvidenceAccessGrant, uuid.UUID(grant_id))
                # Give the authenticated test session a new identity; preserve the old receipt.
                await db.execute(
                    update(AuthSession)
                    .where(AuthSession.id == grant.session_id)
                    .values(id=uuid.uuid4())
                )
            assert (
                await save(
                    verifier,
                    parent,
                    resource_id=resource,
                    attested=True,
                    outcome="supports_review",
                    reason="review_observation",
                )
            ).status_code == 409


async def test_visit_cannot_be_made_positive_and_stale_versions_cannot_overwrite(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        original = await view(verifier, parent)
        assert (
            await save(
                verifier,
                parent,
                "property_visit",
                outcome="supports_review",
                reason="review_observation",
                resource_id=str(uuid.uuid4()),
                attested=True,
            )
        ).status_code == 422
        assert (await save(verifier, parent)).status_code == 200
        assert (await save(verifier, parent, current=original)).status_code == 409
        token = await csrf(verifier)
        current = await view(verifier, parent)
        responses = await asyncio.wait_for(
            asyncio.gather(
                *[
                    verifier.post(
                        f"{ROOT}/{parent}/identity/{verb}",
                        json=expected(current, "identity"),
                        headers={"X-CSRF-Token": token},
                    )
                    for verb in ("submit", "withdraw")
                ]
            ),
            30,
        )
        assert sorted(row.status_code for row in responses) == [200, 409]


@pytest.mark.parametrize("lifecycle", ["withdraw", "cancel", "archive", "closure"])
async def test_lifecycle_cancellation_retains_all_finding_versions(auth_env, lifecycle):
    from tests.auth.support import PASSWORD

    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await save(verifier, parent)).status_code == 200
        assert (await action(verifier, parent, "submit")).status_code == 200
        if lifecycle == "withdraw":
            result = await act(owner, parent, action="withdraw")
        elif lifecycle == "cancel":
            result = await cancel(admin, parent)
        elif lifecycle == "archive":
            result = await write(owner, f"/{parent}/archive", {"expected_version": 1})
        else:
            result = await post(
                owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
            )
        assert result.status_code in {200, 202}
        async with AsyncSession(auth_env.engine) as db:
            assert (
                await db.scalars(
                    select(VerificationFindingEvent.action).order_by(
                        VerificationFindingEvent.version
                    )
                )
            ).all() == ["draft", "submitted", "cancelled"]
            assert await findings.recovery_findings(db) == 0


@pytest.mark.parametrize("change", ["digest", "source"])
async def test_history_tampering_blocks_actions_and_recovery(auth_env, change):
    from app.models.assignment import VerificationAssignmentEvent

    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await save(verifier, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            if change == "digest":
                await db.execute(update(VerificationFindingEvent).values(digest="0" * 64))
            else:
                await db.execute(
                    update(VerificationAssignmentEvent)
                    .where(VerificationAssignmentEvent.action == "accepted")
                    .values(context_digest="0" * 64)
                )
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 503
        async with AsyncSession(auth_env.engine) as db:
            assert await findings.recovery_findings(db) == 1


async def test_failed_finding_and_owner_cancellation_are_transactional(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        original = findings.append

        async def fail(*args, **kwargs):
            await original(*args, **kwargs)
            raise SQLAlchemyError("Synthetic finding commit failure")

        with monkeypatch.context() as failure:
            failure.setattr(findings, "append", fail)
            assert (await save(verifier, parent)).status_code == 503
        assert item(await view(verifier, parent), "identity")["version"] == 0
        assert (await save(verifier, parent)).status_code == 200
        with monkeypatch.context() as failure:
            failure.setattr(findings, "append", fail)
            assert (await act(owner, parent, action="withdraw")).status_code == 503
        assert item(await view(verifier, parent), "identity")["state"] == "draft"
        with pytest.raises(RuntimeError, match="Refusing to discard retained finding history"):
            await migrate(auth_env.database_url, "downgrade", "0025_field_visit_consent")


async def test_deadline_after_await_rolls_back_pending_submission(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await save(verifier, parent)).status_code == 200
        original = findings.append

        async def late(*args, **kwargs):
            event = await original(*args, **kwargs)
            monkeypatch.setattr(findings, "now", lambda: event.expires_at + timedelta(seconds=1))
            return event

        monkeypatch.setattr(findings, "append", late)
        assert (await action(verifier, parent, "submit")).status_code == 409
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(VerificationFindingEvent)) == 1
