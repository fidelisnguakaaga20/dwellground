import asyncio
import os
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIRECTORY
from app.models.assignment import VerificationAssignment
from app.models.auth import AuthSession, User, UserRole
from app.models.evidence_access import EvidenceAccessEvent
from app.services import evidence_access as access
from app.services import media_recovery as recovery
from tests.auth.support import csrf, post
from tests.auth.test_evidence_access import OPTIONS, ROOT, issue, prepare, read
from tests.auth.test_media import runtime
from tests.media_scanner_fixture import synthetic_scanner
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration


async def test_read_quota_cannot_block_explicit_revocation(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            runtime(verifier)[1].auth_admin_mutation_limit = 1
            assert (await read(verifier, grant)).status_code == 429
            assert (
                await post(verifier, f"evidence-access/grants/{grant}/revoke", {})
            ).status_code == 200
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 0


async def test_changed_retained_source_history_blocks_reads_and_recovery(auth_env):
    from app.models.review import ReviewEvent

    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            async with auth_env.engine.begin() as db:
                await db.execute(update(ReviewEvent).values(context_digest="f" * 64))
            assert (await read(verifier, grant)).status_code == 503
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 1


@pytest.mark.parametrize("change", ["session", "mfa", "role", "duty", "owner_closed"])
async def test_session_mfa_role_duty_and_owner_revocation_prevent_existing_grant_reads(
    auth_env, change
):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            actor_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
            async with auth_env.engine.begin() as db:
                if change in {"session", "mfa"}:
                    values = (
                        {"revoked_at": access.now()}
                        if change == "session"
                        else {"mfa_authenticated_at": None}
                    )
                    await db.execute(
                        update(AuthSession)
                        .where(AuthSession.user_id == uuid.UUID(actor_id))
                        .values(**values)
                    )
                elif change == "role":
                    await db.execute(
                        UserRole.__table__.insert().values(
                            user_id=uuid.UUID(actor_id), role="tenant"
                        )
                    )
                elif change == "duty":
                    await db.execute(
                        update(VerificationAssignment).values(
                            due_at=access.now() - timedelta(seconds=1)
                        )
                    )
                else:
                    await db.execute(
                        update(User)
                        .where(User.email == "owner@example.com")
                        .values(status="closed")
                    )
            response = await read(verifier, grant)
            assert response.status_code in {401, 403, 404, 409} and not response.content.startswith(
                b"RIFF"
            )


async def test_second_valid_session_of_same_reviewer_cannot_replay_grant(auth_env):
    from app.core.auth_security import new_session_secret, secret_hash

    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
            auth_env.client(**OPTIONS) as other,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            actor_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
            secret = new_session_secret()
            async with AsyncSession(auth_env.engine) as db, db.begin():
                previous = (
                    await db.scalars(
                        select(AuthSession).where(
                            AuthSession.user_id == uuid.UUID(actor_id),
                            AuthSession.revoked_at.is_(None),
                        )
                    )
                ).one()
                db.add(
                    AuthSession(
                        id=uuid.uuid4(),
                        user_id=previous.user_id,
                        token_hash=secret_hash(secret),
                        created_at=previous.created_at,
                        last_seen_at=previous.last_seen_at,
                        expires_at=previous.expires_at,
                        idle_timeout_seconds=previous.idle_timeout_seconds,
                        remembered=previous.remembered,
                        role_fingerprint=previous.role_fingerprint,
                        mfa_authenticated_at=previous.mfa_authenticated_at,
                    )
                )
            other.cookies.set("dwellground_session", secret)
            assert (await other.get("/api/v1/auth/me")).status_code == 200
            assert (await read(other, grant)).status_code == 404
            assert (await read(verifier, grant)).status_code == 200


@pytest.mark.parametrize("category", ["identity", "photo_review"])
async def test_collection_deadline_further_shortens_the_policy_grant(
    auth_env, monkeypatch, category
):
    from app.models.evidence import EvidenceDocument
    from app.models.evidence_access import EvidenceAccessGrant
    from app.models.photo import PropertyPhoto

    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            collection = access.now() - timedelta(days=7) + timedelta(seconds=30)
            async with auth_env.engine.begin() as db:
                model = PropertyPhoto if category == "photo_review" else EvidenceDocument
                await db.execute(update(model).values(created_at=collection))
            issued = await issue(verifier, parent, category)
            assert issued.status_code == 200
            grant = issued.json()["id"]
            async with AsyncSession(auth_env.engine) as db:
                row = await db.get(EvidenceAccessGrant, uuid.UUID(grant))
                assert row.expires_at == collection + timedelta(days=7)
            monkeypatch.setattr(
                access, "now", lambda: access.datetime.now(access.UTC) + timedelta(seconds=31)
            )
            assert (await read(verifier, grant)).status_code == 409


async def test_read_quota_is_finite_and_explicit_grant_cannot_be_revived(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            for _ in range(access.MAX_READS):
                assert (await read(verifier, grant)).status_code == 200
            assert (await read(verifier, grant)).status_code == 409
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 0
                actions = (await db.scalars(select(EvidenceAccessEvent.action))).all()
                assert actions.count("read") == 20 and actions.count("denied") == 1


async def test_revoke_and_read_race_has_no_post_revocation_success(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            token = await csrf(verifier)
            result = await asyncio.gather(
                *(
                    verifier.post(
                        f"{ROOT}/grants/{grant}/{action}", json={}, headers={"X-CSRF-Token": token}
                    )
                    for action in ("revoke", "read")
                )
            )
            assert result[0].status_code == 200 and result[1].status_code in {200, 409}
            assert (await read(verifier, grant)).status_code == 409
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 0
                actions = (
                    await db.scalars(
                        select(EvidenceAccessEvent.action).order_by(EvidenceAccessEvent.sequence)
                    )
                ).all()
                assert actions[-1] == "revoked"


async def test_audit_database_failure_prevents_image_response(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            original = access.record

            async def fail(database, record, action, events=None):
                if action == "read":
                    raise SQLAlchemyError("synthetic unavailable audit commit")
                return await original(database, record, action, events)

            monkeypatch.setattr(access, "record", fail)
            assert (await read(verifier, grant)).status_code == 503
            async with AsyncSession(auth_env.engine) as db:
                assert (await db.scalars(select(EvidenceAccessEvent.action))).all() == ["issued"]
                assert await access.history_findings(db) == 0


async def test_nonempty_grant_and_audit_history_restores_with_retained_private_media(
    auth_env, monkeypatch
):
    script = recovery_script()
    destination = auth_env.mailbox / "staff-access-snapshot"
    destination.mkdir()

    def source(directory):
        for name in ("source.zip", "source-sha256.json", "configuration.env"):
            (directory / name).write_bytes(b"Synthetic source/config")
        return 1

    monkeypatch.setattr(script, "source_snapshot", source)
    url = make_url(auth_env.database_url.get_secret_value())
    environment = {
        **os.environ,
        "PGHOST": "127.0.0.1",
        "PGPORT": "15432",
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": "dwellground_auth_test",
        "PGCONNECT_TIMEOUT": "5",
    }
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(
                **OPTIONS, field_visits_synthetic=True, media_clamav_port=port
            ) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(
                **OPTIONS, field_visits_synthetic=True, field_findings_synthetic=True
            ) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            from tests.auth.test_field_visit import mutate as visit_mutate
            from tests.auth.test_field_visit import propose as visit_propose
            from tests.auth.test_field_visit import read as visit_read

            assert (await visit_propose(verifier, parent)).status_code == 200
            assert (
                await visit_mutate(
                    owner, parent, await visit_read(owner, parent, True), True, action="consented"
                )
            ).status_code == 200
            assert (
                await visit_mutate(
                    owner, parent, await visit_read(owner, parent, True), True, action="cancelled"
                )
            ).status_code == 200
            for category in ("photo_review", "identity", "letting_authority"):
                grant = (await issue(verifier, parent, category)).json()["id"]
                assert (await read(verifier, grant)).status_code == 200
                assert (
                    await post(verifier, f"evidence-access/grants/{grant}/revoke", {})
                ).status_code == 200
                from tests.auth.test_verification_finding import action, item, save, view

                finding_category = "photo_location" if category == "photo_review" else category
                resource = item(await view(verifier, parent), finding_category)["choices"][0]["id"]
                assert (
                    await save(
                        verifier,
                        parent,
                        finding_category,
                        outcome="supports_review",
                        reason="review_observation",
                        resource_id=resource,
                        attested=True,
                    )
                ).status_code == 200
                assert (
                    await action(verifier, parent, "submit", finding_category)
                ).status_code == 200
            before = await script.fingerprint(auth_env.engine)
            result = await script.backup_restore(
                runtime(owner)[1],
                auth_env.engine,
                destination,
                environment,
                Path(r"C:\Program Files\PostgreSQL\18\bin"),
            )
            recovery.seal_snapshot(destination)
            recovery.verify_snapshot(destination)
            assert result["restored_tables"] == 101 and result["restored_media_files"] == 8
            assert result["row_fingerprints_match"] and result["restored_media_references_match"]
            assert await script.fingerprint(auth_env.engine) == before
            drill = BACKEND_DIRECTORY.parent / ".local/recovery-drills" / result["media_drill_id"]
            assert len(list((drill / "evidence_derivatives").glob("*.webp"))) == 4
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 0
                from app.services.field_visit import recovery_findings as visit_findings

                assert await visit_findings(db) == 0
                from app.models.verification_finding import VerificationFindingEvent
                from app.services.verification_finding import recovery_findings as finding_audit

                assert len((await db.scalars(select(VerificationFindingEvent))).all()) == 6
                assert await finding_audit(db) == 0
