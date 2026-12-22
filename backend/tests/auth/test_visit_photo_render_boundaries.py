import asyncio
import os
import threading
import uuid
from pathlib import Path

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, AsyncSessionTransaction
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIRECTORY
from app.integrations.media_scanner import MediaFailure
from app.models.auth import UserRole
from app.models.visit_photo_render import (
    VisitPhotoDerivative,
    VisitPhotoRenderAttempt,
    VisitPhotoRenderJob,
)
from app.services import evidence, evidence_storage, media_recovery
from app.services import visit_photo_render as render
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_property import write
from tests.auth.test_visit_photo import consent, view
from tests.auth.test_visit_photo_render import SETTINGS, finish, prepared, raster, state
from tests.photo_fixtures import picture
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("change", ["policy", "property", "verifier_role", "original_bytes"])
async def test_changed_context_or_bytes_cannot_prepare(auth_env, monkeypatch, change):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, photo = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await render.claim_job(factory, settings)
        content, _, _ = await render.source_bytes(factory, settings, claim)
        assert content == picture()
        if change == "policy":
            async with auth_env.client() as policy:
                await administrator(
                    auth_env, policy, "visit-raster-policy@example.com", "privileged_administrator"
                )
                assert (await record(policy, recorded_payload())).status_code == 200
        elif change == "property":
            assert (
                await write(owner, f"/{parent}", {"expected_version": 1, "label": "Changed source"})
            ).status_code == 200
        elif change == "verifier_role":
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(UserRole)
                    .where(UserRole.role == "property_verifier")
                    .values(role="field_reporter")
                )
        else:
            path = (
                evidence.quarantine_directory(settings) / f"{uuid.UUID(photo['id']).hex}.quarantine"
            )
            original = path.read_bytes()
            path.write_bytes(picture(color="red"))
            try:
                with pytest.raises(MediaFailure):
                    await render.source_bytes(factory, settings, claim)
                assert not await render.finish_job(
                    factory, settings, claim, failure=MediaFailure("source_changed", permanent=True)
                )
            finally:
                path.write_bytes(original)
            assert (await state(auth_env))[0].status == "failed"
            return
        assert not await finish(factory, settings, claim, await raster())
        assert (await state(auth_env))[0].status == "cancelled"


async def test_withdrawal_waits_for_bounded_authorized_read(auth_env, monkeypatch):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await render.claim_job(factory, settings)
        entered, release = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()
        original = render.evidence_scan.read_original

        def paused(*args):
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(10):
                raise RuntimeError("Synthetic raster read barrier timed out")
            return original(*args)

        monkeypatch.setattr(render.evidence_scan, "read_original", paused)
        reading = asyncio.create_task(render.source_bytes(factory, settings, claim))
        withdrawal = None
        try:
            await asyncio.wait_for(entered.wait(), 10)
            withdrawal = asyncio.create_task(consent(owner, parent, "withdrawn"))
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(withdrawal), 0.2)
        finally:
            release.set()
            result = await asyncio.wait_for(reading, 15)
            if withdrawal:
                assert (await asyncio.wait_for(withdrawal, 15)).status_code == 200
        assert result[0] == picture()
        assert not await finish(factory, settings, claim, await raster())
        assert not (await state(auth_env))[2]


@pytest.mark.parametrize("stage", ["file_write", "flush_deadline", "rollback", "late_ack"])
async def test_interruption_boundaries_preserve_only_possibly_committed_files(
    auth_env, monkeypatch, stage
):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await render.claim_job(factory, settings)
        result = await raster()
        if stage == "file_write":
            original = render.store_pages

            def fail(*args):
                original(*args)
                raise OSError("Synthetic interrupted private write")

            with monkeypatch.context() as scoped:
                scoped.setattr(render, "store_pages", fail)
                with pytest.raises(OSError):
                    await finish(factory, settings, claim, result)
        elif stage == "flush_deadline":
            original = AsyncSession.flush
            reached = []

            async def flush(db, *args, **kwargs):
                value = await original(db, *args, **kwargs)
                attempt = next(
                    (
                        a
                        for a in db.identity_map.values()
                        if isinstance(a, VisitPhotoRenderAttempt) and a.outcome == "ready"
                    ),
                    None,
                )
                if attempt:
                    reached.append(True)
                    until = attempt.authorized_until
                    monkeypatch.setattr(render, "now", lambda: until)
                return value

            with monkeypatch.context() as scoped:
                scoped.setattr(AsyncSession, "flush", flush)
                with pytest.raises(MediaFailure):
                    await finish(factory, settings, claim, result)
            assert reached
        elif stage == "rollback":
            original = AsyncSessionTransaction.__aexit__

            async def rollback(transaction, *args):
                if any(
                    isinstance(a, VisitPhotoRenderAttempt) and a.outcome == "ready"
                    for a in transaction.session.identity_map.values()
                ):
                    await transaction.rollback()
                    raise SQLAlchemyError("Synthetic generation commit rolled back")
                return await original(transaction, *args)

            with monkeypatch.context() as scoped:
                scoped.setattr(AsyncSessionTransaction, "__aexit__", rollback)
                with pytest.raises(SQLAlchemyError):
                    await finish(factory, settings, claim, result)
        else:
            original = render.locked_context

            async def marker(db, *args, **kwargs):
                value = await original(db, *args, **kwargs)
                if value:
                    db.info["raster_until"] = value[4]
                return value

            def after_commit(session):
                if session.info.get("raster_until"):
                    timestamp = session.info["raster_until"]
                    monkeypatch.setattr(render, "now", lambda: timestamp)

            monkeypatch.setattr(render, "locked_context", marker)
            event.listen(Session, "after_commit", after_commit)
            try:
                assert not await finish(factory, settings, claim, result)
            finally:
                event.remove(Session, "after_commit", after_commit)
        job, attempts, pages = await state(auth_env)
        if stage == "late_ack":
            assert job.status == "ready" and len(pages) == 1
        else:
            assert job.status == "running" and not pages
        files = list(evidence_storage.derivative_directory(settings).glob("*.webp"))
        assert len(files) == int(stage in {"rollback", "late_ack"})
        # An attempted but failed commit is uncertain to storage cleanup; retained
        # unreferenced bytes count as an orphan rather than being presumed safe to delete.
        assert len(list(evidence.quarantine_directory(settings).glob("*.quarantine"))) == 1


@pytest.mark.parametrize("quota", ["owner", "physical"])
async def test_shared_retained_and_orphan_limits_refuse_generation(auth_env, monkeypatch, quota):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        if quota == "owner":
            settings.evidence_retained_bytes_limit = len(picture())
        else:
            monkeypatch.setattr(evidence, "MAX_STORAGE_BYTES", len(picture()))
        assert await render.run_one(factory, settings)
        job, attempts, pages = await state(auth_env)
        assert job.status == "failed" and not pages
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        assert (await state(auth_env))[0].status == "cancelled"


async def test_nonempty_raster_receipt_original_derivative_orphan_restoration(
    auth_env, monkeypatch
):
    script = recovery_script()
    destination = auth_env.mailbox / "visit-raster-snapshot"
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
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        assert await render.run_one(factory, settings)
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        directory = evidence_storage.derivative_directory(settings)
        (directory / f"{uuid.uuid4().hex}.webp").write_bytes(b"retained uncertain derivative")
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
        assert result["restored_tables"] == 101 and result["restored_media_files"] == 3
        assert result["preserved_orphan_files"] == 1 and result["row_fingerprints_match"]
        assert (
            result["restored_media_references_match"]
            and await script.fingerprint(auth_env.engine) == before
        )
        drill = BACKEND_DIRECTORY.parent / ".local/recovery-drills" / result["media_drill_id"]
        assert len(list((drill / "evidence_derivatives").glob("*.webp"))) == 2
        async with AsyncSession(auth_env.engine) as db:
            assert await render.history_findings(db) == 0
            assert (await db.scalar(select(VisitPhotoRenderJob.status))) == "cancelled"
            assert (await db.scalar(select(VisitPhotoRenderAttempt.outcome))) == "ready"
            assert await db.scalar(select(VisitPhotoDerivative.id))


async def test_failed_cancellation_rolls_back_ready_generation_and_photo(auth_env, monkeypatch):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        assert await render.run_one(factory, settings)
        original = render.cancel

        async def fail(*args):
            await original(*args)
            raise SQLAlchemyError("Synthetic cancellation rollback")

        with monkeypatch.context() as scoped:
            scoped.setattr(render, "cancel", fail)
            assert (await consent(owner, parent, "withdrawn")).status_code == 503
        job, attempts, pages = await state(auth_env)
        assert job.status == attempts[0].outcome == "ready" and len(pages) == 1
        detail = await view(verifier, parent)
        assert detail["items"][0]["state"] == "quarantined"
        assert detail["items"][0]["preparation_state"] == "ready"


async def test_backfill_retains_cancelled_scan_sources_without_revival(auth_env, monkeypatch):
    from tests.auth.support import migrate

    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        # Model the existing pre-0029 scan/withdrawal history. No generation or
        # prepared bytes exist, so only the disposable empty preparation table
        # may be downgraded by this guarded migration exercise.
        await migrate(auth_env.database_url, "downgrade", "0028_visit_photo_scans")
        await migrate(auth_env.database_url, "upgrade", "head")
        await migrate(auth_env.database_url, "check")
        job, attempts, pages = await state(auth_env)
        assert job.status == "cancelled" and not attempts and not pages
        assert not await render.claim_job(*runtime(verifier))
        async with AsyncSession(auth_env.engine) as db:
            assert await render.history_findings(db) == 0


@pytest.mark.parametrize("stage", ["scan", "preparation"])
async def test_metadata_read_holds_job_snapshot_against_concurrent_claim(
    auth_env, monkeypatch, stage
):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        from tests.auth.test_visit_photo_scan import ready

        helper = ready if stage == "scan" else prepared
        service = render.scan if stage == "scan" else render
        parent, _ = await helper(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        entered, release = asyncio.Event(), asyncio.Event()
        original = service.validate_history

        async def paused(*args):
            if not entered.is_set():
                entered.set()
                await asyncio.wait_for(release.wait(), 10)
            return await original(*args)

        monkeypatch.setattr(service, "validate_history", paused)
        reading = asyncio.create_task(view(verifier, parent))
        claiming = None
        try:
            await asyncio.wait_for(entered.wait(), 10)
            claiming = asyncio.create_task(service.claim_job(factory, settings))
            # Claims use SKIP LOCKED: a metadata reader's protected snapshot
            # makes this job unavailable, without blocking unrelated jobs.
            assert await asyncio.wait_for(asyncio.shield(claiming), 2) is None
        finally:
            release.set()
            results = await asyncio.gather(
                reading, *([claiming] if claiming else []), return_exceptions=True
            )
        assert isinstance(results[0], dict)
        key = "scan_state" if stage == "scan" else "preparation_state"
        assert results[0]["items"][0][key] == "pending"
        assert results[1] is None
        assert await service.claim_job(factory, settings) is not None
