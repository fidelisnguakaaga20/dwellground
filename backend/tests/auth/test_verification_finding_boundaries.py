import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuthSession, UserRole
from app.models.verification_finding import VerificationFinding, VerificationFindingEvent
from app.services import verification_finding as findings
from tests.auth.support import csrf
from tests.auth.test_assignment import cancel
from tests.auth.test_evidence_access import issue
from tests.auth.test_evidence_access import prepare as prepare_media
from tests.auth.test_evidence_access import read as read_image
from tests.auth.test_media import runtime
from tests.auth.test_property import write
from tests.auth.test_review import FIELDS
from tests.auth.test_verification_finding import (
    OPTIONS,
    ROOT,
    action,
    expected,
    item,
    prepare,
    save,
    view,
)
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration


async def test_valid_payload_without_csrf_is_rejected(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        body = {
            **expected(await view(verifier, parent), "identity"),
            "outcome": "not_established",
            "reason": "evidence_missing",
        }
        assert (await verifier.post(f"{ROOT}/{parent}/identity/save", json=body)).status_code == 403
        assert (await save(verifier, parent)).status_code == 200
        async with AsyncSession(auth_env.engine) as db, db.begin():
            with pytest.raises(IntegrityError):
                async with db.begin_nested():
                    await db.execute(
                        update(VerificationFindingEvent).values(
                            outcome="supports_review",
                            reason="review_observation",
                            attested=True,
                            binding_digest="1" * 64,
                            grant_id=None,
                        )
                    )


@pytest.mark.parametrize("change", ["session", "mfa", "role"])
async def test_revoked_authority_cannot_read_or_mutate_retained_findings(auth_env, change):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        current = (await save(verifier, parent)).json()
        actor = uuid.UUID((await verifier.get("/api/v1/auth/me")).json()["id"])
        token = await csrf(verifier)
        async with auth_env.engine.begin() as db:
            if change == "role":
                await db.execute(UserRole.__table__.insert().values(user_id=actor, role="tenant"))
            else:
                values = (
                    {"revoked_at": findings.now()}
                    if change == "session"
                    else {"mfa_authenticated_at": None}
                )
                await db.execute(
                    update(AuthSession).where(AuthSession.user_id == actor).values(**values)
                )
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code in {401, 403}
        response = await verifier.post(
            f"{ROOT}/{parent}/identity/submit",
            json=expected(current, "identity"),
            headers={"X-CSRF-Token": token},
        )
        assert response.status_code in {401, 403}
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(VerificationFindingEvent)) == 1


async def test_reserved_terminal_capacity_and_disabled_mode_do_not_block_duty_cancellation(
    auth_env,
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await save(verifier, parent)).status_code == 200
        async with AsyncSession(auth_env.engine) as db, db.begin():
            head = await db.get(
                VerificationFinding, (uuid.UUID(parent), "identity"), with_for_update=True
            )
            original = await findings.history(db, head)
            snapshot = {key: getattr(original, key) for key in findings.SNAPSHOT}
            for _ in range(254):
                await findings.append(
                    db, head.property_id, head.category, head, original.actor_id, "draft", snapshot
                )
        assert item(await view(verifier, parent), "identity")["version"] == 255
        assert (await save(verifier, parent)).status_code == 409
        runtime(verifier)[1].auth_admin_mutation_limit = 1
        assert (await save(verifier, parent)).status_code == 429
        runtime(admin)[1].field_findings_synthetic = False
        assert (await cancel(admin, parent)).status_code == 200
        async with AsyncSession(auth_env.engine) as db:
            head = await db.get(VerificationFinding, (uuid.UUID(parent), "identity"))
            assert head.version == 256 and (await findings.history(db, head)).action == "cancelled"


async def test_expired_read_cannot_submit_or_refresh_an_observation(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare_media(auth_env, owner, admin, verifier)
            resource = item(await view(verifier, parent), "identity")["choices"][0]["id"]
            grant = (await issue(verifier, parent)).json()["id"]
            assert (await read_image(verifier, grant)).status_code == 200
            payload = {
                "outcome": "inconsistent",
                "reason": "evidence_conflict",
                "resource_id": resource,
                "attested": True,
            }
            assert (await save(verifier, parent, **payload)).status_code == 200
            future = findings.now() + timedelta(minutes=16)
            monkeypatch.setattr(findings, "now", lambda: future)
            current = await view(verifier, parent)
            assert not item(current, "identity")["can_submit"]
            assert (await action(verifier, parent, "submit", current=current)).status_code == 409
            assert (await save(verifier, parent, **payload)).status_code == 409


async def test_foreign_source_and_wrong_category_cannot_support_observation(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, photo = await prepare_media(auth_env, owner, admin, verifier)
            assert (
                await read_image(
                    verifier, (await issue(verifier, parent, "photo_review")).json()["id"]
                )
            ).status_code == 200
            for resource in (photo["id"], str(uuid.uuid4())):
                assert (
                    await save(
                        verifier,
                        parent,
                        resource_id=resource,
                        outcome="supports_review",
                        reason="review_observation",
                        attested=True,
                    )
                ).status_code == 404


@pytest.mark.parametrize("change", ["property", "policy"])
async def test_changed_material_or_policy_context_blocks_submission_without_losing_history(
    auth_env, change
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        current = (await save(verifier, parent)).json()
        if change == "property":
            assert (
                await write(
                    owner,
                    f"/{parent}",
                    {**FIELDS, "description": "Changed synthetic property", "expected_version": 1},
                )
            ).status_code == 200
        else:
            from app.models.auth import User
            from app.models.evidence_policy import EvidencePolicyRevision
            from app.schemas.evidence_policy import EvidencePolicySave
            from app.services import evidence_policy

            async with AsyncSession(auth_env.engine) as db, db.begin():
                policy = await db.get(EvidencePolicyRevision, 1)
                actor = await db.get(User, policy.actor_user_id, with_for_update=True)
                await evidence_policy.save(
                    db,
                    actor,
                    EvidencePolicySave(
                        expected_version=1, state="withdrawn", withdrawal_reason="access_concern"
                    ),
                )
        response = await action(verifier, parent, "submit", current=current)
        assert response.status_code == 409
        async with AsyncSession(auth_env.engine) as db:
            assert await db.scalar(select(func.count()).select_from(VerificationFindingEvent)) == 1
            assert await findings.recovery_findings(db) == 0
