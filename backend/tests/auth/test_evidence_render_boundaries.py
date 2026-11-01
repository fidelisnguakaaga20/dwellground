import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, AsyncSessionTransaction

from app.models.evidence_render import (
    EvidenceDerivativePage,
    EvidenceRenderAttempt,
    EvidenceRenderJob,
)
from app.services import evidence
from app.services import evidence_render as render
from tests.auth.test_evidence import listing
from tests.auth.test_evidence_render import files, prepared, state
from tests.auth.test_media import runtime
from tests.evidence_fixtures import pdf
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("limit", ["bytes", "files"])
async def test_physical_orphans_consume_shared_storage_without_being_deleted(
    auth_env, monkeypatch, limit
):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            await prepared(auth_env, owner)
            folder = auth_env.mailbox / "evidence-derivatives"
            folder.mkdir()
            orphan = folder / f"{uuid.uuid4().hex}.webp"
            orphan.write_bytes(b"synthetic incomplete inaccessible page")
            if limit == "bytes":
                monkeypatch.setattr(
                    evidence, "MAX_STORAGE_BYTES", len(pdf()) + orphan.stat().st_size
                )
            else:
                monkeypatch.setattr(evidence, "MAX_STORAGE_FILES", 2)
            assert await render.run_one(*runtime(owner))
            assert (await state(auth_env))[0].status != "ready"
            assert files(auth_env) == [orphan]
            assert orphan.read_bytes() == b"synthetic incomplete inaccessible page"


async def test_ready_metadata_expires_on_read_without_a_background_job(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent, _ = await prepared(auth_env, owner)
            assert await render.run_one(*runtime(owner))
            monkeypatch.setattr(evidence, "utc_now", lambda: datetime.now(UTC) + timedelta(days=8))
            item = (await listing(owner, parent)).json()["items"][0]
            assert item["derivative_state"] == "stale" and item["derivative_pages"] is None
            assert not item["preview_available"] and (await state(auth_env))[0].status == "ready"


async def test_failed_commit_preserves_possible_orphans_and_reclaims_the_lease(
    auth_env, monkeypatch
):
    original = AsyncSessionTransaction.__aexit__
    triggered = []

    async def fail_commit(transaction, *args):
        ready = any(
            isinstance(r, EvidenceRenderAttempt) and r.outcome == "ready"
            for r in transaction.session.identity_map.values()
        )
        if ready:
            triggered.append(True)
            await transaction.rollback()
            raise SQLAlchemyError("Synthetic uncertain generation commit failure")
        return await original(transaction, *args)

    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            await prepared(auth_env, owner)
            with monkeypatch.context() as scope:
                scope.setattr(AsyncSessionTransaction, "__aexit__", fail_commit)
                with pytest.raises(SQLAlchemyError):
                    await render.run_one(*runtime(owner))
            job, attempts, pages = await state(auth_env)
            assert triggered and job.status == "running" and not pages and len(files(auth_env)) == 1
            old = files(auth_env)[0]
            old_bytes = old.read_bytes()
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(EvidenceRenderJob).values(
                        lease_until=render.now() - timedelta(seconds=1)
                    )
                )
            assert await render.run_one(*runtime(owner))
            job, attempts, pages = await state(auth_env)
            assert job.status == "ready" and [a.outcome for a in attempts] == [
                "interrupted",
                "ready",
            ]
            assert len(pages) == 1 and len(files(auth_env)) == 2 and old.read_bytes() == old_bytes


async def test_malformed_generation_history_is_stale_and_fails_recovery_audit(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent, _ = await prepared(auth_env, owner)
            await render.run_one(*runtime(owner))
            async with auth_env.engine.begin() as db:
                await db.execute(update(EvidenceDerivativePage).values(ordinal=2))
            async with AsyncSession(auth_env.engine) as db:
                assert await render.history_findings(db) > 0
            item = (await listing(owner, parent)).json()["items"][0]
            assert item["derivative_state"] == "stale" and not item["preview_available"]
