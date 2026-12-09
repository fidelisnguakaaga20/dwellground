import asyncio
import os
import threading
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIRECTORY
from app.integrations.media_scanner import MediaFailure
from app.models.visit_photo_scan import VisitPhotoScanAttempt, VisitPhotoScanJob
from app.services import evidence, media_recovery
from app.services import visit_photo_scan as scan
from tests.auth.test_media import runtime
from tests.auth.test_visit_photo import OPTIONS, ROOT, consent, view
from tests.auth.test_visit_photo_scan import complete, ready, state
from tests.media_scanner_fixture import synthetic_scanner
from tests.photo_fixtures import picture
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration


async def test_withdrawal_waits_for_authorized_local_read_then_cancels(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        entered, release = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()
        original = scan.evidence_scan.read_original

        def paused(*args):
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(10):
                raise RuntimeError("Synthetic read barrier timed out")
            return original(*args)

        monkeypatch.setattr(scan.evidence_scan, "read_original", paused)
        read = asyncio.create_task(scan.source_bytes(factory, settings, claim))
        withdrawal = None
        try:
            await asyncio.wait_for(entered.wait(), 10)
            withdrawal = asyncio.create_task(consent(owner, parent, "withdrawn"))
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(withdrawal), 0.2)
        finally:
            release.set()
            content = await asyncio.wait_for(read, 15)
            if withdrawal:
                assert (await asyncio.wait_for(withdrawal, 15)).status_code == 200
        assert content == picture() and not await complete(factory, settings, claim)
        assert (await state(auth_env))[0].status == "cancelled"


@pytest.mark.parametrize("change", ["missing", "changed"])
async def test_original_substitution_never_establishes_a_clean_result(
    auth_env, monkeypatch, change
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        _, photo = await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        path = evidence.quarantine_directory(settings) / f"{uuid.UUID(photo['id']).hex}.quarantine"
        original = path.read_bytes()
        if change == "missing":
            retained = path.with_suffix(".retained-test")
            path.rename(retained)
        else:
            path.write_bytes(picture(color="red"))
        try:
            with pytest.raises(MediaFailure) as failure:
                await scan.source_bytes(factory, settings, claim)
            assert not await scan.finish_job(factory, settings, claim, failure=failure.value)
            job, attempts = await state(auth_env)
            assert job.status == "failed" and attempts[0].scanned_digest is None
        finally:
            if change == "missing":
                retained.rename(path)
            else:
                path.write_bytes(original)


async def test_failed_lifecycle_cancellation_rolls_back_scan_and_photo(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        original = scan.cancel

        async def fail(*args):
            await original(*args)
            raise SQLAlchemyError("Synthetic transactional cancellation failure")

        with monkeypatch.context() as scoped:
            scoped.setattr(scan, "cancel", fail)
            assert (await consent(owner, parent, "withdrawn")).status_code == 503
        assert (await view(verifier, parent))["items"][0]["state"] == "quarantined"
        job, attempts = await state(auth_env)
        assert job.status == attempts[0].outcome == "running"
        assert await complete(factory, settings, claim)


async def test_late_committed_receipt_is_retained_but_not_current(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS, media_scanner="clamav") as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS, media_scanner="clamav") as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        timestamp = scan.now()

        async def marker(db, *args, **kwargs):
            result = await original_context(db, *args, **kwargs)
            db.info["visit_scan_late_commit"] = True
            return result

        original_context = scan.locked_context

        def after_commit(session):
            if session.info.get("visit_scan_late_commit"):
                monkeypatch.setattr(scan, "now", lambda: timestamp + timedelta(days=2))

        monkeypatch.setattr(scan, "locked_context", marker)
        event.listen(Session, "after_commit", after_commit)
        try:
            assert not await complete(factory, settings, claim)
        finally:
            event.remove(Session, "after_commit", after_commit)
        job, attempts = await state(auth_env)
        assert job.status == "scanned" and attempts[0].receipt_digest == scan.seal(attempts[0])
        assert (await view(verifier, parent))["items"][0]["scan_state"] == "stale"
        with pytest.raises(MediaFailure):
            await scan.source_bytes(factory, settings, claim)


async def test_nonempty_scan_receipts_history_original_and_orphan_restore(auth_env, monkeypatch):
    script = recovery_script()
    destination = auth_env.mailbox / "visit-scan-snapshot"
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
    with synthetic_scanner() as (port, captured):
        async with (
            auth_env.client(**OPTIONS, media_scanner="clamav", media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS, media_scanner="clamav", media_clamav_port=port) as admin,
            auth_env.client(**OPTIONS, media_scanner="clamav", media_clamav_port=port) as verifier,
        ):
            parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
            factory, settings = runtime(verifier)
            assert await scan.run_one(factory, settings) and captured == [picture()]
            assert (await consent(owner, parent, "withdrawn")).status_code == 200
            directory = evidence.quarantine_directory(settings)
            (directory / f"{uuid.uuid4().hex}.quarantine").write_bytes(
                b"retained uncertain original"
            )
            before = await script.fingerprint(auth_env.engine)
            result = await script.backup_restore(
                settings,
                auth_env.engine,
                destination,
                environment,
                Path(r"C:\Program Files\PostgreSQL\18\bin"),
            )
            media_recovery.seal_snapshot(destination)
            media_recovery.verify_snapshot(destination)
            assert result["restored_tables"] == 100 and result["restored_media_files"] == 2
            assert result["preserved_orphan_files"] == 1 and result["row_fingerprints_match"]
            assert (
                result["restored_media_references_match"]
                and await script.fingerprint(auth_env.engine) == before
            )
            drill = BACKEND_DIRECTORY.parent / ".local/recovery-drills" / result["media_drill_id"]
            assert len(list((drill / "evidence").glob("*.quarantine"))) == 2
            async with AsyncSession(auth_env.engine) as db:
                assert await scan.history_findings(db) == 0
                assert await db.scalar(select(func.count()).select_from(VisitPhotoScanAttempt)) == 1
                assert (await db.scalar(select(VisitPhotoScanJob.status))) == "cancelled"
            assert (await verifier.get(f"{ROOT}/{parent}")).json()["items"][0][
                "scan_state"
            ] == "cancelled"
