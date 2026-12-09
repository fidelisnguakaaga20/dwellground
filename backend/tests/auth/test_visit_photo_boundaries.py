import asyncio
import os
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIRECTORY
from app.models.auth import AuthSession, UserRole
from app.models.visit_photo import VisitPhoto, VisitPhotoConsent, VisitPhotoEvent
from app.services import evidence, media_recovery
from app.services import visit_photo as photos
from tests.auth.support import csrf
from tests.auth.test_media import runtime
from tests.auth.test_property import write
from tests.auth.test_review import FIELDS, act
from tests.auth.test_visit_photo import OPTIONS, ROOT, active, consent, prepare, upload, view
from tests.evidence_fixtures import pdf
from tests.photo_fixtures import picture
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "content", [b"fake", pdf(), picture()[:20]], ids=["invalid-header", "pdf", "truncated-image"]
)
async def test_content_validation_never_creates_a_visit_record_for_invalid_images(
    auth_env, monkeypatch, content
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        response = await upload(verifier, parent, content=content)
        assert response.status_code == 422
        assert (await view(verifier, parent))["items"] == []


@pytest.mark.parametrize("change", ["property", "role", "session", "deadline", "permission"])
async def test_changes_during_stream_validation_cannot_commit_a_photo(
    auth_env, monkeypatch, change
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        timestamp = await active(verifier, parent, monkeypatch)
        actor = uuid.UUID((await verifier.get("/api/v1/auth/me")).json()["id"])
        original = evidence.inspect_document

        async def changed(content):
            result = await original(content)
            if change == "property":
                assert (
                    await write(
                        owner,
                        f"/{parent}",
                        {**FIELDS, "description": "Changed synthetic unit", "expected_version": 1},
                    )
                ).status_code == 200
            elif change == "permission":
                assert (await consent(owner, parent, "withdrawn")).status_code == 200
            elif change == "deadline":
                monkeypatch.setattr(photos, "now", lambda: timestamp + timedelta(hours=2))
            else:
                async with auth_env.engine.begin() as db:
                    if change == "role":
                        await db.execute(
                            UserRole.__table__.insert().values(user_id=actor, role="tenant")
                        )
                    else:
                        await db.execute(
                            update(AuthSession)
                            .where(AuthSession.user_id == actor)
                            .values(revoked_at=timestamp)
                        )
            return result

        monkeypatch.setattr(evidence, "inspect_document", changed)
        result = await upload(verifier, parent)
        assert result.status_code in {401, 403, 409}
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(VisitPhoto)) == 0


async def test_removal_and_retry_retain_bytes_and_do_not_revive_selection(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        key = uuid.uuid4()
        row = (await upload(verifier, parent, request_id=key)).json()
        token = await csrf(verifier)
        result = await verifier.post(
            f"{ROOT}/{parent}/{row['id']}/remove",
            json={"expected_version": 1},
            headers={"X-CSRF-Token": token},
        )
        assert result.status_code == 200 and result.json()["items"][0]["state"] == "removed"
        assert (await upload(verifier, parent, request_id=key)).json()["state"] == "removed"
        async with AsyncSession(auth_env.engine) as db:
            assert await evidence.retained_bytes(
                db, uuid.UUID((await owner.get("/api/v1/auth/me")).json()["id"])
            ) == len(picture())
            assert await photos.recovery_findings(db) == 0


async def test_competing_same_key_uploads_create_one_retained_original(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        current = await view(verifier, parent)
        key, token = uuid.uuid4(), await csrf(verifier)

        async def send():
            return await verifier.post(
                f"{ROOT}/{parent}/{current['version']}/{key}/upload",
                content=picture(),
                headers={
                    "X-CSRF-Token": token,
                    "Content-Type": "application/octet-stream",
                    "X-Visit-Photo-Attestation": "confirmed",
                },
            )

        responses = await asyncio.wait_for(asyncio.gather(send(), send()), 45)
        assert [r.status_code for r in responses] == [200, 200]
        assert responses[0].json()["id"] == responses[1].json()["id"]
        assert len(list((auth_env.mailbox / "evidence").glob("*.quarantine"))) == 1


async def test_late_commit_preserves_original_and_reports_uncertainty(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        # The session idle deadline can advance during CSRF/authentication reads.
        # The immutable agreed end is an upper bound on the final upload deadline.
        deadline = (await view(verifier, parent))["ends_at"]
        from datetime import datetime

        original = photos.append_photo

        async def delayed(db, *args, **kwargs):
            result = await original(db, *args, **kwargs)
            db.info["visit_photo_late_commit"] = True
            return result

        def after_commit(session):
            if session.info.get("visit_photo_late_commit"):
                monkeypatch.setattr(photos, "now", lambda: datetime.fromisoformat(deadline))

        monkeypatch.setattr(photos, "append_photo", delayed)
        event.listen(Session, "after_commit", after_commit)
        try:
            response = await upload(verifier, parent)
        finally:
            event.remove(Session, "after_commit", after_commit)
        assert response.status_code == 409 and "may have been recorded" in response.text
        assert len(list((auth_env.mailbox / "evidence").glob("*.quarantine"))) == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await db.scalar(select(func.count()).select_from(VisitPhoto)) == 1
            assert await photos.recovery_findings(db) == 0


async def test_shared_owner_and_orphan_quotas_count_retained_visit_files(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        assert (await upload(verifier, parent)).status_code == 200
        runtime(verifier)[1].evidence_retained_bytes_limit = len(picture())
        assert (await upload(verifier, parent)).status_code == 409
        runtime(verifier)[1].evidence_retained_bytes_limit = 64 * 1024 * 1024
        orphan = (
            evidence.quarantine_directory(runtime(verifier)[1]) / f"{uuid.uuid4().hex}.quarantine"
        )
        orphan.write_bytes(b"retained uncertain original")
        monkeypatch.setattr(evidence, "MAX_STORAGE_BYTES", len(picture()) + orphan.stat().st_size)
        assert (await upload(verifier, parent)).status_code == 409
        assert orphan.read_bytes() == b"retained uncertain original"
        assert (await consent(owner, parent, "withdrawn")).status_code == 200


async def test_consent_capacity_reserves_owner_withdrawal_and_lifecycle_rollback(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        assert (await upload(verifier, parent)).status_code == 200
        real = photos.end_photo

        async def fail(*args, **kwargs):
            await real(*args, **kwargs)
            raise SQLAlchemyError("Synthetic withdrawal failure")

        with monkeypatch.context() as failure:
            failure.setattr(photos, "end_photo", fail)
            assert (await act(owner, parent, action="withdraw")).status_code == 503
        assert (await view(verifier, parent))["items"][0]["state"] == "quarantined"
        async with AsyncSession(auth_env.engine) as db, db.begin():
            head = await db.get(VisitPhotoConsent, uuid.UUID(parent), with_for_update=True)
            previous = await photos.history(db, head)
            values = {
                key: getattr(previous, key)
                for key in (
                    "visit_version",
                    "policy_version",
                    "policy_digest",
                    "owner_id",
                    "verifier_id",
                )
            }
            for _ in range(254):
                await photos.append_consent(
                    db, head.property_id, head, previous.owner_id, "permitted", values
                )
        runtime(owner)[1].visit_photos_synthetic = False
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        async with AsyncSession(auth_env.engine) as db:
            head = await db.get(VisitPhotoConsent, uuid.UUID(parent))
            assert head.version == 256 and (await photos.history(db, head)).action == "cancelled"
            assert await photos.recovery_findings(db) == 0


async def test_nonempty_visit_consent_photo_history_and_orphans_restore_exactly(
    auth_env, monkeypatch
):
    script = recovery_script()
    destination = auth_env.mailbox / "visit-photo-snapshot"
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
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        assert (await upload(verifier, parent)).status_code == 200
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        directory = evidence.quarantine_directory(runtime(owner)[1])
        (directory / f"{uuid.uuid4().hex}.quarantine").write_bytes(b"retained orphan")
        before = await script.fingerprint(auth_env.engine)
        result = await script.backup_restore(
            runtime(owner)[1],
            auth_env.engine,
            destination,
            environment,
            Path(r"C:\Program Files\PostgreSQL\18\bin"),
        )
        media_recovery.seal_snapshot(destination)
        media_recovery.verify_snapshot(destination)
        assert (
            result["restored_tables"] == 100
            and result["restored_media_files"] == 2
            and result["preserved_orphan_files"] == 1
        )
        assert result["row_fingerprints_match"] and result["restored_media_references_match"]
        assert await script.fingerprint(auth_env.engine) == before
        drill = BACKEND_DIRECTORY.parent / ".local/recovery-drills" / result["media_drill_id"]
        assert len(list((drill / "evidence").glob("*.quarantine"))) == 2
        async with AsyncSession(auth_env.engine) as db:
            assert await photos.recovery_findings(db) == 0
            assert await db.scalar(select(func.count()).select_from(VisitPhotoEvent)) == 2
