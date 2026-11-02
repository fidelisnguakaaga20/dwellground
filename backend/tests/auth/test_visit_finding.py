import uuid

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuthSession
from app.models.verification_finding import VerificationFindingEvent
from app.models.visit_photo_access import VisitPhotoAccessGrant
from app.services import verification_finding as findings
from app.services import visit_photo_access as access
from tests.auth.support import migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_verification_finding import action, item, save, view
from tests.auth.test_visit_photo import consent
from tests.auth.test_visit_photo_access import OPTIONS as ACCESS_OPTIONS
from tests.auth.test_visit_photo_access import issue, read, ready, revoke

pytestmark = pytest.mark.integration
OPTIONS = {**ACCESS_OPTIONS, "field_findings_synthetic": True}
POSITIVE = {"outcome": "supports_review", "reason": "review_observation", "attested": True}


async def visit_ready(auth_env, owner, admin, verifier, monkeypatch):
    parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
    # Findings observe on the same appointment-time clock as the visit-photo receipts.
    monkeypatch.setattr(findings, "now", access.now)
    return parent


async def visit_choice(verifier, parent):
    choices = item(await view(verifier, parent), "property_visit")["choices"]
    assert len(choices) == 1
    return choices[0]["id"]


async def viewed(verifier, parent):
    grant = await issue(verifier, parent)
    assert grant.status_code == 200, grant.status_code
    assert (await read(verifier, grant.json()["id"])).status_code == 200
    return grant.json()["id"]


async def events(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        return list(
            (
                await db.scalars(
                    select(VerificationFindingEvent).order_by(VerificationFindingEvent.version)
                )
            ).all()
        )


async def test_positive_visit_finding_needs_a_recent_read_and_stays_unreviewed(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await visit_ready(auth_env, owner, admin, verifier, monkeypatch)
        resource = await visit_choice(verifier, parent)
        payload = {**POSITIVE, "resource_id": resource}
        assert (await save(verifier, parent, "property_visit", **payload)).status_code == 409
        assert (
            await save(verifier, parent, "property_visit", **{**payload, "attested": False})
        ).status_code == 422
        grant = await viewed(verifier, parent)
        assert (
            await save(
                verifier, parent, "property_visit", **{**payload, "resource_id": str(uuid.uuid4())}
            )
        ).status_code == 409
        saved = await save(verifier, parent, "property_visit", **payload)
        assert saved.status_code == 200, saved.status_code
        row = item(saved.json(), "property_visit")
        assert row["outcome"] == "supports_review" and row["resource_id"] == resource
        assert row["effective_state"] == "draft" and row["can_submit"]
        submitted = await action(verifier, parent, "submit", "property_visit")
        assert submitted.status_code == 200
        row = item(submitted.json(), "property_visit")
        assert row["state"] == "submitted" and row["review_result"] == "unreviewed"
        assert not row["check_passed"] and not submitted.json()["publication_eligible"]
        assert "binding" not in submitted.text and grant not in submitted.text
        history = await events(auth_env)
        assert [e.action for e in history] == ["draft", "submitted"]
        assert all(e.visit_grant_id == uuid.UUID(grant) and e.grant_id is None for e in history)
        async with AsyncSession(auth_env.engine) as db:
            assert await findings.recovery_findings(db) == 0
            assert await access.history_findings(db) == 0


async def test_conflict_is_recorded_and_a_revoked_viewer_keeps_its_receipt(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await visit_ready(auth_env, owner, admin, verifier, monkeypatch)
        resource = await visit_choice(verifier, parent)
        grant = await viewed(verifier, parent)
        assert (await revoke(verifier, grant)).status_code == 200
        assert (await read(verifier, grant)).status_code == 409
        result = await save(
            verifier,
            parent,
            "property_visit",
            outcome="inconsistent",
            reason="evidence_conflict",
            resource_id=resource,
            attested=True,
        )
        assert result.status_code == 200
        assert item(result.json(), "property_visit")["outcome"] == "inconsistent"
        assert (await action(verifier, parent, "submit", "property_visit")).status_code == 200
        assert (await action(verifier, parent, "withdraw", "property_visit")).status_code == 200
        async with AsyncSession(auth_env.engine) as db:
            assert await findings.recovery_findings(db) == 0


async def test_visit_photos_cannot_support_other_checks_or_another_session(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await visit_ready(auth_env, owner, admin, verifier, monkeypatch)
        resource = await visit_choice(verifier, parent)
        grant = await viewed(verifier, parent)
        for category in ("photo_location", "identity"):
            result = await save(verifier, parent, category, **POSITIVE, resource_id=resource)
            assert result.status_code in {404, 409}, (category, result.status_code)
        assert (await save(verifier, parent, "identity", reason="visit_pending")).status_code == 422
        async with AsyncSession(auth_env.engine) as db, db.begin():
            record = await db.get(VisitPhotoAccessGrant, uuid.UUID(grant))
            # Give the signed-in test session a new identity; the old receipt is retained.
            await db.execute(
                update(AuthSession)
                .where(AuthSession.id == record.session_id)
                .values(id=uuid.uuid4())
            )
        assert (
            await save(verifier, parent, "property_visit", **POSITIVE, resource_id=resource)
        ).status_code == 409
        assert not await events(auth_env)


async def test_owner_and_administrator_cannot_record_visit_findings(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await visit_ready(auth_env, owner, admin, verifier, monkeypatch)
        resource = await visit_choice(verifier, parent)
        await viewed(verifier, parent)
        assert (await viewed(admin, parent)) is not None
        for client in (owner, admin):
            result = await post(
                client,
                f"verification-findings/{parent}/property_visit/save",
                {
                    "expected_version": 0,
                    "expected_assignment_version": 1,
                    "expected_review_version": 1,
                    "expected_context": "0" * 64,
                    **POSITIVE,
                    "resource_id": resource,
                },
            )
            assert result.status_code == 403
        assert not await events(auth_env)


@pytest.mark.parametrize("change", ["photo_withdrawn", "duty_cancelled"])
async def test_source_changes_make_a_visit_finding_stale_or_cancelled(
    auth_env, monkeypatch, change
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await visit_ready(auth_env, owner, admin, verifier, monkeypatch)
        resource = await visit_choice(verifier, parent)
        await viewed(verifier, parent)
        assert (
            await save(verifier, parent, "property_visit", **POSITIVE, resource_id=resource)
        ).status_code == 200
        if change == "photo_withdrawn":
            assert (await consent(owner, parent, "withdrawn")).status_code == 200
            current = item(await view(verifier, parent), "property_visit")
            assert current["effective_state"] == "stale" and not current["can_submit"]
            assert current["choices"] == [] and current["can_withdraw"]
            assert [e.action for e in await events(auth_env)] == ["draft"]
        else:
            assert (await cancel(admin, parent)).status_code == 200
            assert [e.action for e in await events(auth_env)] == ["draft", "cancelled"]
        async with AsyncSession(auth_env.engine) as db:
            assert await findings.recovery_findings(db) == 0


async def test_tampered_visit_reference_blocks_actions_and_recovery(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await visit_ready(auth_env, owner, admin, verifier, monkeypatch)
        resource = await visit_choice(verifier, parent)
        await viewed(verifier, parent)
        assert (
            await save(verifier, parent, "property_visit", **POSITIVE, resource_id=resource)
        ).status_code == 200
        second = await viewed(verifier, parent)
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(VerificationFindingEvent).values(visit_grant_id=uuid.UUID(second))
            )
        assert (
            await verifier.get(f"/api/v1/auth/verification-findings/{parent}")
        ).status_code == 503
        async with AsyncSession(auth_env.engine) as db:
            assert await findings.recovery_findings(db) == 1


async def test_downgrade_refuses_retained_visit_findings(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await visit_ready(auth_env, owner, admin, verifier, monkeypatch)
        resource = await visit_choice(verifier, parent)
        await viewed(verifier, parent)
        assert (
            await save(verifier, parent, "property_visit", **POSITIVE, resource_id=resource)
        ).status_code == 200
    with pytest.raises(RuntimeError, match="retained visit finding history"):
        await migrate(auth_env.database_url, "downgrade", "0032_area_corrections")
    assert len(await events(auth_env)) == 1
