import asyncio
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, AsyncSessionTransaction

from app.integrations.media_scanner import MediaFailure
from app.models.evidence_render import (
    EvidenceDerivativePage,
    EvidenceRenderAttempt,
    EvidenceRenderJob,
)
from app.models.evidence_scan import EvidenceScanAttempt
from app.models.property import Property
from app.services import evidence
from app.services import evidence_render as render
from app.services.evidence_scan import run_one as scan_document
from tests.auth.support import PASSWORD, migrate, post
from tests.auth.test_evidence import listing, prepare, upload
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_property import ROOT, write
from tests.evidence_fixtures import pdf
from tests.media_scanner_fixture import synthetic_scanner
from tests.photo_fixtures import picture

pytestmark = pytest.mark.integration


async def prepared(auth_env, owner, content=None):
    parent = await prepare(auth_env, owner)
    document = (await upload(owner, parent, content=content)).json()
    assert await scan_document(*runtime(owner))
    return parent, document


def files(auth_env):
    return list((auth_env.mailbox / "evidence-derivatives").glob("*.webp"))


async def state(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        job = (await db.scalars(select(EvidenceRenderJob))).one()
        attempts = list(
            (
                await db.scalars(
                    select(EvidenceRenderAttempt).order_by(EvidenceRenderAttempt.number)
                )
            ).all()
        )
        pages = list(
            (
                await db.scalars(
                    select(EvidenceDerivativePage).order_by(EvidenceDerivativePage.ordinal)
                )
            ).all()
        )
        return job, attempts, pages


@pytest.mark.parametrize("content", [pdf(pages=2), picture()], ids=["PDF", "PNG"])
async def test_real_private_raster_generation_has_exact_receipts_and_no_reader(auth_env, content):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent, document = await prepared(auth_env, owner, content)
            assert (await listing(owner, parent)).json()["items"][0][
                "derivative_state"
            ] == "pending"
            assert await render.run_one(*runtime(owner))
            job, attempts, pages = await state(auth_env)
            assert job.status == "ready" and attempts[0].outcome == "ready"
            assert len(pages) == (2 if content.startswith(b"%PDF") else 1)
            assert len(files(auth_env)) == len(pages)
            for page in pages:
                data = (
                    auth_env.mailbox / "evidence-derivatives" / f"{page.id.hex}.webp"
                ).read_bytes()
                assert hashlib.sha256(data).hexdigest() == page.content_digest
                assert len(data) == page.byte_size and data[:4] == b"RIFF"
            result = await listing(owner, parent)
            data = result.json()["items"][0]
            assert data["derivative_state"] == "ready" and data["derivative_pages"] == len(pages)
            assert not data["preview_available"] and not data["staff_file_access_enabled"]
            assert (
                "generation" not in result.text
                and "renderer" not in result.text
                and "digest" not in result.text
            )
            for suffix in ("/preview", "/original", "/pages/1"):
                assert (
                    await owner.get(f"{ROOT}/{parent}/evidence/{document['id']}{suffix}")
                ).status_code == 404
            assert not await render.run_one(*runtime(owner))
            async with AsyncSession(auth_env.engine) as db:
                assert await render.history_findings(db) == 0
                assert await evidence.retained_bytes(
                    db,
                    (
                        await db.get(
                            Property,
                            uuid.UUID(parent),
                        )
                    ).owner_id,
                ) == len(content) + sum(p.byte_size for p in pages)


async def test_unconfigured_scan_and_disabled_processing_never_prepare_pages(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        await upload(owner, parent)
        assert await scan_document(*runtime(owner))
        assert not await render.run_one(*runtime(owner))
        assert (await listing(owner, parent)).json()["items"][0][
            "derivative_state"
        ] == "unavailable"
        assert not files(auth_env)


@pytest.mark.parametrize("change", ["source", "receipt", "disabled"])
async def test_changed_source_receipt_or_runtime_cannot_be_rendered(auth_env, monkeypatch, change):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent, document = await prepared(auth_env, owner)
            factory, settings = runtime(owner)
            if change == "source":
                (
                    auth_env.mailbox / "evidence" / f"{uuid.UUID(document['id']).hex}.quarantine"
                ).write_bytes(b"changed synthetic original")
            elif change == "receipt":
                async with auth_env.engine.begin() as db:
                    await db.execute(update(EvidenceScanAttempt).values(scanned_digest="a" * 64))
            else:
                settings.evidence_synthetic_intake = False
            called = []

            async def forbidden(*args):
                called.append(True)
                raise AssertionError("No decoding should occur")

            monkeypatch.setattr(render, "convert_bytes", forbidden)
            worked = await render.run_one(factory, settings)
            assert worked == (change != "disabled") and not called and not files(auth_env)
            assert (await state(auth_env))[0].status != "ready"


@pytest.mark.parametrize("action", ["remove", "archive", "closure"])
async def test_withdrawal_cancels_render_lease_without_deleting_originals(auth_env, action):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent, document = await prepared(auth_env, owner)
            factory, settings = runtime(owner)
            claim = await render.claim_job(factory, settings)
            if action == "remove":
                response = await write(
                    owner, f"/{parent}/evidence/{document['id']}/remove", {"expected_version": 1}
                )
            elif action == "archive":
                response = await write(owner, f"/{parent}/archive", {"expected_version": 1})
            else:
                response = await post(
                    owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            assert response.status_code in {200, 202}
            assert not await render.finish_job(
                factory, settings, claim, failure=MediaFailure("synthetic_failure")
            )
            job, attempts, pages = await state(auth_env)
            assert job.status == "cancelled" and attempts[0].outcome == "cancelled" and not pages
            assert len(list((auth_env.mailbox / "evidence").glob("*.quarantine"))) == 1
            async with AsyncSession(auth_env.engine) as db:
                assert await render.history_findings(db) == 0


@pytest.mark.parametrize("change", ["content", "policy", "expiry"])
async def test_context_change_during_conversion_rejects_the_generation(
    auth_env, monkeypatch, change
):
    original = render.convert_bytes
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent, _ = await prepared(auth_env, owner)

            async def changed(*args):
                result = await original(*args)
                if change == "content":
                    assert (
                        await write(
                            owner,
                            f"/{parent}",
                            {"expected_version": 1, "label": "Changed synthetic rental"},
                        )
                    ).status_code == 200
                elif change == "policy":
                    async with auth_env.client() as admin:
                        await administrator(
                            auth_env,
                            admin,
                            email="replacement@example.com",
                            role="privileged_administrator",
                        )
                        assert (await record(admin, recorded_payload())).status_code == 200
                else:
                    monkeypatch.setattr(
                        evidence, "utc_now", lambda: datetime.now(UTC) + timedelta(days=8)
                    )
                return result

            monkeypatch.setattr(render, "convert_bytes", changed)
            assert await render.run_one(*runtime(owner))
            assert (await state(auth_env))[0].status == "cancelled" and not files(auth_env)


async def test_expiry_after_file_write_rolls_back_and_removes_only_new_pages(auth_env, monkeypatch):
    original = render.store_pages

    def expired(*args):
        original(*args)
        monkeypatch.setattr(evidence, "utc_now", lambda: datetime.now(UTC) + timedelta(days=8))

    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            await prepared(auth_env, owner)
            monkeypatch.setattr(render, "store_pages", expired)
            assert await render.run_one(*runtime(owner))
            job, attempts, pages = await state(auth_env)
            assert job.status == "cancelled" and not pages and not files(auth_env)
            assert attempts[0].outcome == "cancelled"


async def test_skip_locked_reclaim_and_three_interruption_limit_reject_stale_workers(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            await prepared(auth_env, owner)
            factory, settings = runtime(owner)
            claims = await asyncio.gather(
                render.claim_job(factory, settings), render.claim_job(factory, settings)
            )
            assert sum(c is not None for c in claims) == 1
            first = next(c for c in claims if c)
            for index in range(3):
                async with auth_env.engine.begin() as db:
                    await db.execute(
                        update(EvidenceRenderJob).values(
                            lease_until=render.now() - timedelta(seconds=1)
                        )
                    )
                replacement = await render.claim_job(factory, settings)
                if index < 2:
                    assert replacement is not None and replacement.token != first.token
                else:
                    assert replacement is None
            assert not await render.finish_job(
                factory, settings, first, failure=MediaFailure("old_worker")
            )
            job, attempts, pages = await state(auth_env)
            assert job.status == "failed" and job.attempts == 3 and not pages
            assert [a.outcome for a in attempts] == ["interrupted"] * 3


async def test_account_retained_bytes_and_orphan_storage_limits_block_new_pages(
    auth_env, monkeypatch
):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            await prepared(auth_env, owner)
            factory, settings = runtime(owner)
            settings.evidence_retained_bytes_limit = len(pdf())
            assert await render.run_one(factory, settings)
            assert (await state(auth_env))[0].status == "failed" and not files(auth_env)


async def test_committed_but_lost_receipt_keeps_pages_and_does_not_repeat_generation(
    auth_env, monkeypatch
):
    original = AsyncSessionTransaction.__aexit__
    triggered = []

    async def uncertain(transaction, *args):
        ready = any(
            isinstance(r, EvidenceRenderAttempt) and r.outcome == "ready"
            for r in transaction.session.identity_map.values()
        )
        result = await original(transaction, *args)
        if ready and not triggered:
            triggered.append(True)
            raise SQLAlchemyError("Synthetic lost generation receipt")
        return result

    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent, _ = await prepared(auth_env, owner)
            with monkeypatch.context() as scope:
                scope.setattr(AsyncSessionTransaction, "__aexit__", uncertain)
                with pytest.raises(SQLAlchemyError):
                    await render.run_one(*runtime(owner))
            assert triggered and len(files(auth_env)) == 1
            assert (await state(auth_env))[0].status == "ready"
            assert not await render.run_one(*runtime(owner))
            assert (await listing(owner, parent)).json()["items"][0]["derivative_state"] == "ready"


async def test_migration_backfills_only_pending_jobs_and_preserves_scanned_original(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent, document = await prepared(auth_env, owner)
            job, _, _ = await state(auth_env)
            token = job.source_scan_token
            async with auth_env.engine.begin() as db:
                await db.execute(delete(EvidenceRenderJob))
            await migrate(auth_env.database_url, "downgrade", "0022_evidence_scanning")
            await migrate(auth_env.database_url, "upgrade", "head")
            await migrate(auth_env.database_url, "check")
            job, attempts, pages = await state(auth_env)
            assert (
                job.status == "pending"
                and job.source_scan_token == token
                and not attempts
                and not pages
            )
            assert not files(auth_env)
            assert await render.run_one(*runtime(owner))
            with pytest.raises(RuntimeError, match="Refusing to discard retained document history"):
                await migrate(auth_env.database_url, "downgrade", "0022_evidence_scanning")
