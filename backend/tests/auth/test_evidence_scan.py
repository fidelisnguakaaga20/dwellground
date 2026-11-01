import asyncio
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, AsyncSessionTransaction

from app.integrations.media_scanner import MediaFailure
from app.models.auth import User
from app.models.evidence import EvidenceDocument
from app.models.evidence_scan import EvidenceScanAttempt, EvidenceScanJob
from app.services import evidence_scan as scan
from tests.auth.support import PASSWORD, migrate, post
from tests.auth.test_evidence import files, listing, prepare, upload
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_property import ROOT, write
from tests.evidence_fixtures import pdf
from tests.media_scanner_fixture import VERSION, synthetic_scanner
from tests.photo_fixtures import picture

pytestmark = pytest.mark.integration


async def state(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        job = (await db.scalars(select(EvidenceScanJob))).one()
        attempts = (
            await db.scalars(select(EvidenceScanAttempt).order_by(EvidenceScanAttempt.number))
        ).all()
        return job, attempts


async def test_transactional_idempotent_job_and_default_scanner_block(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        key = uuid.uuid4()
        uploaded = await upload(owner, parent, request_id=key)
        assert uploaded.status_code == 200 and uploaded.json()["scan_state"] == "pending"
        assert (await upload(owner, parent, request_id=key)).json() == uploaded.json()
        assert await scan.run_one(*runtime(owner))
        job, attempts = await state(auth_env)
        assert job.status == "blocked" and job.attempts == 1 and job.lease_token is None
        assert attempts[0].error_code == "scanner_unconfigured"
        assert attempts[0].scanner_version is None and attempts[0].scanned_digest is None
        assert not await scan.run_one(*runtime(owner))
        assert len(files(auth_env)) == 1
        result = (await listing(owner, parent)).json()["items"][0]
        assert result["scan_state"] == "blocked" and not result["preview_available"]


@pytest.mark.parametrize("content", [pdf(), picture()], ids=["PDF", "PNG"])
async def test_exact_bytes_scanned_but_no_access_or_verification(auth_env, content):
    with synthetic_scanner() as (port, captured):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent = await prepare(auth_env, owner)
            document = (await upload(owner, parent, content=content)).json()
            assert await scan.run_one(*runtime(owner))
            job, attempts = await state(auth_env)
            assert job.status == "scanned" and captured == [content]
            assert attempts[0].scanned_digest == hashlib.sha256(content).hexdigest()
            assert attempts[0].scanner_version == VERSION[:-1].decode()
            result = await listing(owner, parent)
            assert result.json()["items"][0]["scan_state"] == "scanned"
            assert not result.json()["items"][0]["preview_available"]
            assert "ClamAV" not in result.text and "digest" not in result.text
            for suffix in ("", "/preview", "/original"):
                assert (
                    await owner.get(f"{ROOT}/{parent}/evidence/{document['id']}{suffix}")
                ).status_code == 404
            async with AsyncSession(auth_env.engine) as db:
                assert await scan.history_findings(db) == 0


@pytest.mark.parametrize(
    "reply,expected",
    [
        (b"stream: Synthetic.Test FOUND\0", "rejected"),
        (b"stream: unknown\0", "retry"),
        (b"stream: OK\0unexpected", "retry"),
    ],
)
async def test_scanner_rejection_and_malformed_protocol_never_succeed(auth_env, reply, expected):
    with synthetic_scanner(lambda _: reply) as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent = await prepare(auth_env, owner)
            await upload(owner, parent)
            assert await scan.run_one(*runtime(owner))
            job, attempts = await state(auth_env)
            assert job.status == expected and attempts[0].scanned_digest is None
            assert not (await listing(owner, parent)).json()["items"][0]["preview_available"]


async def test_disabled_runtime_cannot_claim_or_read(auth_env, monkeypatch):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        factory, settings = runtime(owner)
        settings.evidence_synthetic_intake = False
        called = []
        monkeypatch.setattr(scan, "scan_bytes", lambda *_: called.append(True))
        assert not await scan.run_one(factory, settings)
        job, attempts = await state(auth_env)
        assert job.status == "pending" and attempts == [] and called == []


async def test_skip_locked_claim_expiry_reclaim_and_stale_result(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        factory, settings = runtime(owner)
        claims = await asyncio.gather(
            scan.claim_job(factory, settings), scan.claim_job(factory, settings)
        )
        first = next(c for c in claims if c is not None)
        assert sum(c is not None for c in claims) == 1
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(EvidenceScanJob).values(lease_until=scan.now() - timedelta(seconds=1))
            )
        second = await scan.claim_job(factory, settings)
        assert second is not None and second.token != first.token
        assert not await scan.finish_job(
            factory, settings, first, failure=MediaFailure("scanner_unavailable")
        )
        job, attempts = await state(auth_env)
        assert job.lease_token == second.token and job.attempts == 2
        assert [a.outcome for a in attempts] == ["interrupted", "running"]
        await scan.finish_job(
            factory, settings, second, failure=MediaFailure("scanner_unconfigured", blocked=True)
        )
        assert (await state(auth_env))[0].status == "blocked"


async def test_retry_backoff_and_five_attempt_limit(auth_env, monkeypatch):
    def unavailable(*_):
        raise MediaFailure("scanner_unavailable")

    monkeypatch.setattr(scan, "scan_bytes", unavailable)
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        for number in range(1, 6):
            assert await scan.run_one(*runtime(owner))
            job, attempts = await state(auth_env)
            assert job.attempts == number and len(attempts) == number
            assert job.status == ("failed" if number == 5 else "retry")
            assert all(a.scanned_digest is None for a in attempts)
            if number < 5:
                assert job.available_at > scan.now()
                assert not await scan.run_one(*runtime(owner))
                async with auth_env.engine.begin() as db:
                    await db.execute(
                        update(EvidenceScanJob).values(
                            available_at=scan.now() - timedelta(seconds=1)
                        )
                    )
        assert not await scan.run_one(*runtime(owner))


@pytest.mark.parametrize("change", ["missing", "changed"])
async def test_missing_or_changed_original_is_not_sent_to_scanner(auth_env, monkeypatch, change):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        path = files(auth_env)[0]
        if change == "missing":
            path.unlink()  # this test's generated original only
        else:
            path.write_bytes(b"synthetic changed bytes")
        called = []
        monkeypatch.setattr(scan, "scan_bytes", lambda *_: called.append(True))
        assert await scan.run_one(*runtime(owner))
        job, attempts = await state(auth_env)
        assert job.status in {"failed", "retry"} and not called
        assert attempts[0].scanned_digest is None


@pytest.mark.parametrize("action", ["remove", "archive", "closure"])
async def test_withdrawal_cancels_running_lease_and_keeps_receipt_history(auth_env, action):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        document = (await upload(owner, parent)).json()
        factory, settings = runtime(owner)
        claim = await scan.claim_job(factory, settings)
        if action == "remove":
            result = await write(
                owner, f"/{parent}/evidence/{document['id']}/remove", {"expected_version": 1}
            )
        elif action == "archive":
            result = await write(owner, f"/{parent}/archive", {"expected_version": 1})
        else:
            result = await post(
                owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
            )
        assert result.status_code in {200, 202}
        assert not await scan.finish_job(
            factory,
            settings,
            claim,
            scanner_version=VERSION[:-1].decode(),
            digest=hashlib.sha256(pdf()).hexdigest(),
        )
        job, attempts = await state(auth_env)
        assert job.status == "cancelled" and job.lease_token is None
        assert attempts[0].outcome == "cancelled" and len(files(auth_env)) == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await scan.history_findings(db) == 0


@pytest.mark.parametrize("change", ["policy", "content", "suspended"])
async def test_changes_during_scan_cancel_the_result(auth_env, change):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        factory, settings = runtime(owner)
        claim = await scan.claim_job(factory, settings)
        content = await scan.source_bytes(factory, settings, claim)
        if change == "policy":
            async with auth_env.client() as admin:
                await administrator(
                    auth_env,
                    admin,
                    email="replacement@example.com",
                    role="privileged_administrator",
                )
                assert (await record(admin, recorded_payload())).status_code == 200
        elif change == "content":
            assert (
                await write(
                    owner,
                    f"/{parent}",
                    {"expected_version": 1, "label": "Changed synthetic label"},
                )
            ).status_code == 200
        else:
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(User).where(User.email == "owner@example.com").values(status="suspended")
                )
        assert not await scan.finish_job(
            factory,
            settings,
            claim,
            scanner_version=VERSION[:-1].decode(),
            digest=hashlib.sha256(content).hexdigest(),
        )
        assert (await state(auth_env))[0].status == "cancelled"


async def test_category_deadline_and_policy_expiry_are_enforced(auth_env, monkeypatch):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        factory, settings = runtime(owner)
        claim = await scan.claim_job(factory, settings)
        content = await scan.source_bytes(factory, settings, claim)
        # Collection-based deadline even when the policy's own validity is longer.
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(EvidenceDocument).values(created_at=scan.now() - timedelta(days=8))
            )
        assert not await scan.finish_job(
            factory,
            settings,
            claim,
            scanner_version=VERSION[:-1].decode(),
            digest=hashlib.sha256(content).hexdigest(),
        )
        assert (await state(auth_env))[0].status == "cancelled"


async def test_policy_expiry_after_final_flush_prevents_success(auth_env, monkeypatch):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        factory, settings = runtime(owner)
        claim = await scan.claim_job(factory, settings)
        original = AsyncSession.flush
        crossed = []

        async def flush(database, *args, **kwargs):
            result = await original(database, *args, **kwargs)
            if any(
                isinstance(r, EvidenceScanAttempt) and r.outcome == "scanned"
                for r in database.identity_map.values()
            ):
                crossed.append(True)
                monkeypatch.setattr(
                    "app.services.evidence.utc_now", lambda: datetime.now(UTC) + timedelta(days=8)
                )
            return result

        with monkeypatch.context() as scope:
            scope.setattr(AsyncSession, "flush", flush)
            assert not await scan.finish_job(
                factory,
                settings,
                claim,
                scanner_version=VERSION[:-1].decode(),
                digest=hashlib.sha256(pdf()).hexdigest(),
            )
        assert crossed
        job, attempts = await state(auth_env)
        assert job.status == "cancelled" and attempts[0].scanned_digest is None


async def test_success_becomes_stale_on_policy_expiry_without_a_worker(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent = await prepare(auth_env, owner)
            await upload(owner, parent)
            await scan.run_one(*runtime(owner))
            assert (await listing(owner, parent)).json()["items"][0]["scan_state"] == "scanned"
            monkeypatch.setattr(
                "app.services.evidence.utc_now", lambda: datetime.now(UTC) + timedelta(days=8)
            )
            response = (await listing(owner, parent)).json()
            assert response["items"][0]["scan_state"] == "stale"
            assert (
                not response["items"][0]["binding_current"]
                and not response["synthetic_intake_available"]
            )
            job, attempts = await state(auth_env)
            assert job.status == "scanned" and attempts[0].outcome == "scanned"


async def test_runtime_mode_mutation_cannot_claim(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        factory, settings = runtime(owner)
        settings.environment = "development"  # deliberately bypass Settings construction
        with pytest.raises(HTTPException) as failure:
            await scan.claim_job(factory, settings)
        assert failure.value.status_code == 503
        job, attempts = await state(auth_env)
        assert job.status == "pending" and not attempts


async def test_five_interrupted_leases_stop_without_a_sixth_attempt(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        factory, settings = runtime(owner)
        for _ in range(5):
            assert await scan.claim_job(factory, settings) is not None
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(EvidenceScanJob).values(lease_until=scan.now() - timedelta(seconds=1))
                )
        assert await scan.claim_job(factory, settings) is None
        assert await scan.claim_job(factory, settings) is None
        job, attempts = await state(auth_env)
        assert job.status == "failed" and job.attempts == 5
        assert [a.outcome for a in attempts] == ["interrupted"] * 5
        async with AsyncSession(auth_env.engine) as db:
            assert await scan.history_findings(db) == 0


async def test_failed_final_commit_keeps_lease_for_recovery(auth_env, monkeypatch):
    original = AsyncSessionTransaction.__aexit__
    triggered = []

    async def fail_commit(transaction, *args):
        if any(
            isinstance(r, EvidenceScanAttempt) and r.outcome == "scanned"
            for r in transaction.session.identity_map.values()
        ):
            triggered.append(True)
            await transaction.rollback()
            raise SQLAlchemyError("Synthetic precommit scan failure")
        return await original(transaction, *args)

    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent = await prepare(auth_env, owner)
            await upload(owner, parent)
            with monkeypatch.context() as scope:
                scope.setattr(AsyncSessionTransaction, "__aexit__", fail_commit)
                with pytest.raises(SQLAlchemyError):
                    await scan.run_one(*runtime(owner))
            job, attempts = await state(auth_env)
            assert triggered and job.status == "running" and attempts[0].outcome == "running"
            assert attempts[0].scanned_digest is None and len(files(auth_env)) == 1
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(EvidenceScanJob).values(lease_until=scan.now() - timedelta(seconds=1))
                )
            assert await scan.run_one(*runtime(owner))
            job, attempts = await state(auth_env)
            assert job.status == "scanned" and [a.outcome for a in attempts] == [
                "interrupted",
                "scanned",
            ]


async def test_invalid_receipt_and_duplicate_completion_fail_closed(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        factory, settings = runtime(owner)
        claim = await scan.claim_job(factory, settings)
        assert not await scan.finish_job(
            factory, settings, claim, scanner_version="untrusted", digest="a" * 64
        )
        assert (await state(auth_env))[0].status == "failed"
        assert not await scan.finish_job(
            factory,
            settings,
            claim,
            scanner_version=VERSION[:-1].decode(),
            digest=hashlib.sha256(pdf()).hexdigest(),
        )


async def test_successful_but_lost_commit_receipt_is_not_repeated(auth_env, monkeypatch):
    original = AsyncSessionTransaction.__aexit__
    interrupted = []

    async def uncertain(transaction, *args):
        scanned = any(
            isinstance(r, EvidenceScanAttempt) and r.outcome == "scanned"
            for r in transaction.session.identity_map.values()
        )
        result = await original(transaction, *args)
        if scanned and not interrupted:
            interrupted.append(True)
            raise SQLAlchemyError("Synthetic committed scan receipt interruption")
        return result

    with synthetic_scanner() as (port, captured):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent = await prepare(auth_env, owner)
            await upload(owner, parent)
            with monkeypatch.context() as scope:
                scope.setattr(AsyncSessionTransaction, "__aexit__", uncertain)
                with pytest.raises(SQLAlchemyError):
                    await scan.run_one(*runtime(owner))
            assert interrupted and (await state(auth_env))[0].status == "scanned"
            assert not await scan.run_one(*runtime(owner)) and captured == [pdf()]
            assert len(files(auth_env)) == 1


async def test_receipt_constraints_history_tampering_and_nonempty_downgrade(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent = await prepare(auth_env, owner)
            await upload(owner, parent)
            await scan.run_one(*runtime(owner))
            async with auth_env.engine.begin() as db:
                for values in (
                    {"scanned_digest": None},
                    {"scanner_version": None},
                    {"finished_at": None},
                    {"number": 6},
                ):
                    with pytest.raises(IntegrityError):
                        async with db.begin_nested():
                            await db.execute(update(EvidenceScanAttempt).values(**values))
                await db.execute(update(EvidenceScanAttempt).values(scanned_digest="a" * 64))
            async with AsyncSession(auth_env.engine) as db:
                assert await scan.history_findings(db) > 0
            assert (await listing(owner, parent)).json()["items"][0]["scan_state"] == "stale"
            with pytest.raises(RuntimeError, match="Refusing to discard retained document history"):
                await migrate(auth_env.database_url, "downgrade", "0021_evidence_quarantine")


async def test_additive_migration_backfills_without_reviving_withdrawn_documents(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        first = (await upload(owner, parent)).json()
        assert (
            await write(owner, f"/{parent}/evidence/{first['id']}/remove", {"expected_version": 1})
        ).status_code == 200
        assert (await upload(owner, parent, content=picture())).status_code == 200
        originals = {p.name: p.read_bytes() for p in files(auth_env)}
        # Reconstruct the previous schema in this guarded synthetic fixture only.
        # No attempts/receipts have been made, and no real records are touched.
        async with auth_env.engine.begin() as db:
            await db.execute(delete(EvidenceScanJob))
        await migrate(auth_env.database_url, "downgrade", "0021_evidence_quarantine")
        await migrate(auth_env.database_url, "upgrade", "head")
        await migrate(auth_env.database_url, "check")
        async with AsyncSession(auth_env.engine) as db:
            jobs = list((await db.scalars(select(EvidenceScanJob))).all())
            assert {j.status for j in jobs} == {"pending", "cancelled"}
            assert all(j.attempts == 0 and j.lease_token is None for j in jobs)
            assert await scan.history_findings(db) == 0
        assert originals == {p.name: p.read_bytes() for p in files(auth_env)}
