import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, AsyncSessionTransaction

from app.integrations.media_scanner import MediaFailure
from app.models.auth import UserRole
from app.models.visit_photo_scan import VisitPhotoScanAttempt, VisitPhotoScanJob
from app.services import visit_photo_scan as scan
from tests.auth.support import PASSWORD, migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_field_visit import mutate as appointment_decision
from tests.auth.test_field_visit import read as appointment_read
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_property import write
from tests.auth.test_review import act
from tests.auth.test_visit_photo import OPTIONS, ROOT, active, consent, prepare, upload, view
from tests.media_scanner_fixture import VERSION, synthetic_scanner
from tests.photo_fixtures import picture

pytestmark = pytest.mark.integration
SCANNER_VERSION = VERSION[:-1].decode()
DIGEST = hashlib.sha256(picture()).hexdigest()


async def ready(auth_env, owner, admin, verifier, monkeypatch):
    parent = await prepare(auth_env, owner, admin, verifier)
    timestamp = await active(verifier, parent, monkeypatch)
    monkeypatch.setattr(scan, "now", lambda: timestamp)
    uploaded = await upload(verifier, parent)
    assert uploaded.status_code == 200, uploaded.status_code
    return parent, uploaded.json()


async def state(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        job = (await db.scalars(select(VisitPhotoScanJob))).one()
        attempts = list(
            (
                await db.scalars(
                    select(VisitPhotoScanAttempt).order_by(VisitPhotoScanAttempt.number)
                )
            ).all()
        )
        return job, attempts


async def complete(factory, settings, claim):
    return await scan.finish_job(
        factory, settings, claim, scanner_version=SCANNER_VERSION, scanned_digest=DIGEST
    )


async def test_transactional_job_retry_and_unconfigured_scanner_never_grants_access(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        timestamp = await active(verifier, parent, monkeypatch)
        monkeypatch.setattr(scan, "now", lambda: timestamp)
        key = uuid.uuid4()
        first = await upload(verifier, parent, request_id=key)
        assert first.status_code == 200 and first.json()["scan_state"] == "pending"
        assert (await upload(verifier, parent, request_id=key)).json() == first.json()
        assert await scan.run_one(*runtime(verifier))
        job, attempts = await state(auth_env)
        assert job.status == "blocked" and len(attempts) == 1
        assert (
            attempts[0].error_code == "scanner_unconfigured" and attempts[0].scanned_digest is None
        )
        assert not await scan.run_one(*runtime(verifier))
        detail = await view(verifier, parent)
        assert detail["items"][0]["scan_state"] == "blocked" and not detail["file_access_enabled"]
        assert "receipt_digest" not in str(detail) and "scanner_version" not in str(detail)


async def test_actual_protocol_exact_original_and_retained_receipt_no_reader(auth_env, monkeypatch):
    with synthetic_scanner() as (port, captured):
        async with (
            auth_env.client(**OPTIONS, media_scanner="clamav", media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS, media_scanner="clamav", media_clamav_port=port) as admin,
            auth_env.client(**OPTIONS, media_scanner="clamav", media_clamav_port=port) as verifier,
        ):
            parent, photo = await ready(auth_env, owner, admin, verifier, monkeypatch)
            assert await scan.run_one(*runtime(verifier)) and captured == [picture()]
            assert not await scan.run_one(*runtime(verifier))
            job, attempts = await state(auth_env)
            assert job.status == "scanned" and attempts[0].scanned_digest == DIGEST
            assert attempts[0].receipt_digest == scan.seal(attempts[0])
            detail = await view(verifier, parent)
            assert detail["items"][0]["scan_state"] == "scanned" and not detail["visit_completed"]
            for suffix in ("read", "preview", "original"):
                assert (
                    await verifier.get(f"{ROOT}/{parent}/{photo['id']}/{suffix}")
                ).status_code == 404
            assert not detail["publication_eligible"]


@pytest.mark.parametrize(
    "reply,expected",
    [(b"stream: Synthetic.Test FOUND\0", "rejected"), (b"stream: invalid\0", "retry")],
)
async def test_protocol_rejection_and_malformed_reply(auth_env, monkeypatch, reply, expected):
    with synthetic_scanner(lambda _: reply) as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_scanner="clamav", media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS, media_scanner="clamav", media_clamav_port=port) as verifier,
        ):
            await ready(auth_env, owner, admin, verifier, monkeypatch)
            assert await scan.run_one(*runtime(verifier))
            job, attempts = await state(auth_env)
            assert job.status == expected and attempts[0].scanned_digest is None
            assert attempts[0].receipt_digest == scan.seal(attempts[0])


@pytest.mark.parametrize(
    "setting", ["visit_photos_synthetic", "field_visits_synthetic", "evidence_synthetic_intake"]
)
async def test_disabled_guard_cannot_claim_or_read(auth_env, monkeypatch, setting):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        setattr(settings, setting, False)
        called = []
        monkeypatch.setattr(scan, "scan_bytes", lambda *_: called.append(True))
        assert not await scan.run_one(factory, settings) and not called
        with pytest.raises(MediaFailure):
            await scan.source_bytes(factory, settings, claim)
        assert not await complete(factory, settings, claim)
        assert (await state(auth_env))[0].status == "cancelled"


async def test_claim_race_expired_lease_and_finite_recovery(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claims = await asyncio.gather(
            scan.claim_job(factory, settings), scan.claim_job(factory, settings)
        )
        first = next(c for c in claims if c)
        assert sum(c is not None for c in claims) == 1
        for _ in range(4):
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(VisitPhotoScanJob).values(lease_until=scan.now() - timedelta(seconds=1))
                )
            assert await scan.claim_job(factory, settings)
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(VisitPhotoScanJob).values(lease_until=scan.now() - timedelta(seconds=1))
            )
        assert await scan.claim_job(factory, settings) is None
        assert not await complete(factory, settings, first)
        assert await scan.claim_job(factory, settings) is None
        job, attempts = await state(auth_env)
        assert job.status == "failed" and job.attempts == 5
        assert [a.outcome for a in attempts] == ["interrupted"] * 5
        async with AsyncSession(auth_env.engine) as db:
            assert await scan.history_findings(db) == 0


@pytest.mark.parametrize(
    "lifecycle",
    ["photo_permission", "appointment", "duty", "review", "archive", "closure", "remove"],
)
async def test_lifecycle_cancels_running_attempt_and_retains_original(
    auth_env, monkeypatch, lifecycle
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, photo = await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        if lifecycle == "photo_permission":
            settings.visit_photos_synthetic = False
            result = await consent(owner, parent, "withdrawn")
        elif lifecycle == "appointment":
            result = await appointment_decision(
                owner, parent, await appointment_read(owner, parent, True), True, action="cancelled"
            )
        elif lifecycle == "duty":
            result = await cancel(admin, parent)
        elif lifecycle == "review":
            result = await act(owner, parent, action="withdraw")
        elif lifecycle == "archive":
            result = await write(owner, f"/{parent}/archive", {"expected_version": 1})
        elif lifecycle == "closure":
            result = await post(
                owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
            )
        else:
            from tests.auth.support import csrf

            result = await verifier.post(
                f"{ROOT}/{parent}/{photo['id']}/remove",
                headers={"X-CSRF-Token": await csrf(verifier)},
                json={"expected_version": 1},
            )
        assert result.status_code in {200, 202}, result.status_code
        assert not await complete(factory, settings, claim)
        job, attempts = await state(auth_env)
        assert job.status == attempts[0].outcome == "cancelled"
        assert len(list((auth_env.mailbox / "evidence").glob("*.quarantine"))) == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await scan.history_findings(db) == 0


@pytest.mark.parametrize("change", ["policy", "property", "verifier_role"])
async def test_changes_after_read_cancel_result(auth_env, monkeypatch, change):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        assert await scan.source_bytes(factory, settings, claim) == picture()
        if change == "policy":
            async with auth_env.client() as policy:
                await administrator(
                    auth_env,
                    policy,
                    "replacement-scan-policy@example.com",
                    "privileged_administrator",
                )
                assert (await record(policy, recorded_payload())).status_code == 200
        elif change == "property":
            assert (
                await write(owner, f"/{parent}", {"expected_version": 1, "label": "Changed source"})
            ).status_code == 200
        else:
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(UserRole)
                    .where(UserRole.role == "property_verifier")
                    .values(role="field_reporter")
                )
        assert not await complete(factory, settings, claim)
        assert (await state(auth_env))[0].status == "cancelled"


async def test_processing_after_window_does_not_extend_upload_permission(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        ends = datetime.fromisoformat((await view(verifier, parent))["ends_at"])
        later = ends + timedelta(seconds=1)
        monkeypatch.setattr(scan, "now", lambda: later)
        monkeypatch.setattr("app.services.visit_photo.now", lambda: later)
        monkeypatch.setattr("app.services.field_visit.utc_now", lambda: later)
        assert (await upload(verifier, parent)).status_code == 409
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        assert await scan.source_bytes(factory, settings, claim) == picture()
        assert await complete(factory, settings, claim)
        assert not (await view(owner, parent, True))["visit_completed"]


@pytest.mark.parametrize("boundary", ["lease", "policy"])
async def test_boundary_crossing_after_final_flush_prevents_success(
    auth_env, monkeypatch, boundary
):
    if boundary == "policy":
        original_payload = recorded_payload

        def short_policy():
            from datetime import UTC

            value = original_payload()
            value["valid_until"] = (datetime.now(UTC) + timedelta(minutes=11)).isoformat()
            return value

        monkeypatch.setattr("tests.auth.test_visit_photo.recorded_payload", short_policy)
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        original = AsyncSession.flush
        reached = []

        async def flush(database, *args, **kwargs):
            result = await original(database, *args, **kwargs)
            attempt = next(
                (
                    a
                    for a in database.identity_map.values()
                    if isinstance(a, VisitPhotoScanAttempt) and a.outcome == "scanned"
                ),
                None,
            )
            if attempt and not reached:
                reached.append(True)
                deadline = attempt.authorized_until
                monkeypatch.setattr(scan, "now", lambda: deadline)
            return result

        with monkeypatch.context() as scoped:
            scoped.setattr(AsyncSession, "flush", flush)
            assert not await complete(factory, settings, claim)
        assert reached
        job, attempts = await state(auth_env)
        assert (
            job.status == attempts[0].outcome == "cancelled" and attempts[0].scanned_digest is None
        )


async def test_failed_and_ambiguous_commits_preserve_lease_or_receipt(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        original = AsyncSessionTransaction.__aexit__

        async def fail(transaction, *args):
            if any(
                isinstance(a, VisitPhotoScanAttempt) and a.outcome == "scanned"
                for a in transaction.session.identity_map.values()
            ):
                await transaction.rollback()
                raise SQLAlchemyError("Synthetic uncommitted scan failure")
            return await original(transaction, *args)

        with monkeypatch.context() as scoped:
            scoped.setattr(AsyncSessionTransaction, "__aexit__", fail)
            with pytest.raises(SQLAlchemyError):
                await complete(factory, settings, claim)
        assert (await state(auth_env))[0].status == "running"

        async def uncertain(transaction, *args):
            scanned = any(
                isinstance(a, VisitPhotoScanAttempt) and a.outcome == "scanned"
                for a in transaction.session.identity_map.values()
            )
            result = await original(transaction, *args)
            if scanned:
                raise SQLAlchemyError("Synthetic committed acknowledgement lost")
            return result

        with monkeypatch.context() as scoped:
            scoped.setattr(AsyncSessionTransaction, "__aexit__", uncertain)
            with pytest.raises(SQLAlchemyError):
                await complete(factory, settings, claim)
        assert (await state(auth_env))[0].status == "scanned"
        assert not await complete(factory, settings, claim)
        assert len(list((auth_env.mailbox / "evidence").glob("*.quarantine"))) == 1


async def test_backoff_invalid_receipt_seal_constraints_and_downgrade(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await scan.claim_job(factory, settings)
        assert not await scan.finish_job(
            factory, settings, claim, failure=MediaFailure("scan_unavailable")
        )
        assert await scan.claim_job(factory, settings) is None
        async with auth_env.engine.begin() as db:
            await db.execute(update(VisitPhotoScanJob).values(available_at=scan.now()))
        claim = await scan.claim_job(factory, settings)
        assert not await scan.finish_job(
            factory, settings, claim, scanner_version="untrusted", scanned_digest=DIGEST
        )
        job, attempts = await state(auth_env)
        assert job.status == "failed" and len(attempts) == 2
        async with auth_env.engine.begin() as db:
            with pytest.raises(IntegrityError):
                async with db.begin_nested():
                    await db.execute(update(VisitPhotoScanAttempt).values(receipt_digest=None))
            await db.execute(update(VisitPhotoScanAttempt).values(receipt_digest="a" * 64))
        async with AsyncSession(auth_env.engine) as db:
            assert await scan.history_findings(db) > 0
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 503
        with pytest.raises(
            RuntimeError, match="Refusing to discard retained visit-photo scan attempts"
        ):
            await migrate(auth_env.database_url, "downgrade", "0027_visit_photo_quarantine")


async def test_additive_backfill_never_revives_removed_original(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        assert (await consent(owner, parent)).status_code == 200
        assert (await upload(verifier, parent)).status_code == 200
        files = {
            p.name: p.read_bytes() for p in (auth_env.mailbox / "evidence").glob("*.quarantine")
        }
        async with auth_env.engine.begin() as db:
            await db.execute(delete(VisitPhotoScanJob))
        await migrate(auth_env.database_url, "downgrade", "0027_visit_photo_quarantine")
        await migrate(auth_env.database_url, "upgrade", "head")
        await migrate(auth_env.database_url, "check")
        async with AsyncSession(auth_env.engine) as db:
            jobs = list((await db.scalars(select(VisitPhotoScanJob))).all())
            assert {j.status for j in jobs} == {"pending", "cancelled"}
            assert await scan.history_findings(db) == 0
        assert files == {
            p.name: p.read_bytes() for p in (auth_env.mailbox / "evidence").glob("*.quarantine")
        }
