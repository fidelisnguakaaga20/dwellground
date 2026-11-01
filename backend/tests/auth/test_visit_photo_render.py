import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, AsyncSessionTransaction

from app.integrations.media_scanner import MediaFailure
from app.models.visit_photo_render import (
    VisitPhotoDerivative,
    VisitPhotoRenderAttempt,
    VisitPhotoRenderJob,
)
from app.models.visit_photo_scan import VisitPhotoScanAttempt
from app.services import evidence, evidence_render, evidence_storage
from app.services import visit_photo_render as render
from app.services import visit_photo_scan as scan
from tests.auth.support import PASSWORD, migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_field_visit import mutate as appointment_decision
from tests.auth.test_field_visit import read as appointment_read
from tests.auth.test_media import runtime
from tests.auth.test_property import write
from tests.auth.test_review import act
from tests.auth.test_visit_photo import OPTIONS, ROOT, consent, upload, view
from tests.auth.test_visit_photo_scan import complete, ready
from tests.media_scanner_fixture import synthetic_scanner
from tests.photo_fixtures import picture

pytestmark = pytest.mark.integration
SETTINGS = {**OPTIONS, "media_scanner": "clamav"}


async def prepared(auth_env, owner, admin, verifier, monkeypatch):
    parent, photo = await ready(auth_env, owner, admin, verifier, monkeypatch)
    monkeypatch.setattr(render, "now", scan.now)
    factory, settings = runtime(verifier)
    assert await complete(factory, settings, await scan.claim_job(factory, settings))
    return parent, photo


async def state(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        job = (await db.scalars(select(VisitPhotoRenderJob))).one()
        attempts = list(
            (
                await db.scalars(
                    select(VisitPhotoRenderAttempt).order_by(VisitPhotoRenderAttempt.number)
                )
            ).all()
        )
        pages = list((await db.scalars(select(VisitPhotoDerivative))).all())
        return job, attempts, pages


async def raster():
    return await evidence_render.convert_bytes(picture(), "PNG", 1)


async def finish(factory, settings, claim, result):
    return await render.finish_job(factory, settings, claim, renderer=result[0], pages=result[1])


async def test_actual_scanner_and_native_raster_private_metadata_and_exact_files(
    auth_env, monkeypatch
):
    with synthetic_scanner() as (port, captured):
        async with (
            auth_env.client(**{**SETTINGS, "media_clamav_port": port}) as owner,
            auth_env.client(**SETTINGS) as admin,
            auth_env.client(**{**SETTINGS, "media_clamav_port": port}) as verifier,
        ):
            parent, photo = await ready(auth_env, owner, admin, verifier, monkeypatch)
            monkeypatch.setattr(render, "now", scan.now)
            factory, settings = runtime(verifier)
            assert (await view(verifier, parent))["items"][0][
                "preparation_state"
            ] == "awaiting_scan"
            assert await scan.run_one(factory, settings) and captured == [picture()]
            assert await render.run_one(factory, settings)
            assert not await render.run_one(factory, settings)
            job, attempts, pages = await state(auth_env)
            assert job.status == attempts[0].outcome == "ready" and len(pages) == 1
            assert attempts[0].receipt_digest == render.seal(attempts[0], pages[0])
            path = evidence_storage.derivative_directory(settings) / f"{pages[0].id.hex}.webp"
            assert hashlib.sha256(path.read_bytes()).hexdigest() == pages[0].content_digest
            async with AsyncSession(auth_env.engine) as db:
                assert await render.history_findings(db) == 0
                from app.models.property import Property

                parent_row = await db.get(Property, uuid.UUID(parent))
                assert (
                    await evidence.retained_bytes(db, parent_row.owner_id)
                    == len(picture()) + pages[0].byte_size
                )
            for client, owner_view in ((owner, True), (verifier, False)):
                detail = await view(client, parent, owner_view)
                assert detail["items"][0]["preparation_state"] == "ready"
                assert (
                    not detail["items"][0]["file_access_enabled"] and not detail["visit_completed"]
                )
                assert not detail["publication_eligible"]
                assert "receipt_digest" not in str(detail) and "content_digest" not in str(detail)
            for suffix in ("read", "preview", "original", "derivative"):
                assert (
                    await verifier.get(f"{ROOT}/{parent}/{photo['id']}/{suffix}")
                ).status_code == 404


@pytest.mark.parametrize(
    "setting",
    [
        "visit_photos_synthetic",
        "field_visits_synthetic",
        "evidence_synthetic_intake",
        "media_scanner",
    ],
)
async def test_runtime_guards_before_read_and_finalization(auth_env, monkeypatch, setting):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await render.claim_job(factory, settings)
        setattr(settings, setting, "unconfigured" if setting == "media_scanner" else False)
        assert not await render.claim_job(factory, settings)
        with pytest.raises(MediaFailure):
            await render.source_bytes(factory, settings, claim)
        assert not await finish(factory, settings, claim, await raster())
        job, attempts, pages = await state(auth_env)
        assert job.status == attempts[0].outcome == "cancelled" and not pages


async def test_claim_race_backoff_and_three_interrupted_attempts(auth_env, monkeypatch):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claims = await asyncio.gather(
            render.claim_job(factory, settings), render.claim_job(factory, settings)
        )
        first = next(c for c in claims if c)
        assert sum(c is not None for c in claims) == 1
        assert not await render.finish_job(
            factory, settings, first, failure=MediaFailure("temporary_failure")
        )
        assert await render.claim_job(factory, settings) is None
        async with auth_env.engine.begin() as db:
            await db.execute(update(VisitPhotoRenderJob).values(available_at=render.now()))
        assert await render.claim_job(factory, settings)
        for _ in range(2):
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(VisitPhotoRenderJob).values(
                        lease_until=render.now() - timedelta(seconds=1)
                    )
                )
            await render.claim_job(factory, settings)
        job, attempts, pages = await state(auth_env)
        assert job.status == "failed" and job.attempts == 3 and not pages
        assert [a.outcome for a in attempts] == ["retry", "interrupted", "interrupted"]
        assert not await finish(factory, settings, first, await raster())
        async with AsyncSession(auth_env.engine) as db:
            assert await render.history_findings(db) == 0


@pytest.mark.parametrize(
    "lifecycle",
    ["photo_permission", "appointment", "duty", "review", "archive", "closure", "remove"],
)
async def test_transactional_cancellation_retains_ready_or_running_generations(
    auth_env, monkeypatch, lifecycle
):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, photo = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await render.claim_job(factory, settings)
        if lifecycle in {"photo_permission", "archive", "closure"}:
            assert await finish(factory, settings, claim, await raster())
        if lifecycle == "photo_permission":
            runtime(owner)[1].visit_photos_synthetic = False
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
        assert not await finish(factory, settings, claim, await raster())
        job, attempts, pages = await state(auth_env)
        assert job.status == "cancelled" and job.ready_token is None
        assert attempts[0].outcome == (
            "ready" if lifecycle in {"photo_permission", "archive", "closure"} else "cancelled"
        )
        assert len(pages) == int(attempts[0].outcome == "ready")
        assert len(list(evidence.quarantine_directory(settings).glob("*.quarantine"))) == 1
        assert len(list(evidence_storage.derivative_directory(settings).glob("*.webp"))) == len(
            pages
        )
        async with AsyncSession(auth_env.engine) as db:
            assert await render.history_findings(db) == 0


async def test_after_appointment_preparation_never_extends_uploads(auth_env, monkeypatch):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        timestamp = datetime.fromisoformat((await view(verifier, parent))["ends_at"]) + timedelta(
            seconds=1
        )
        for service, attribute in (
            (render, "now"),
            (scan, "now"),
            (scan.visit_photo, "now"),
            (scan.field_visit, "utc_now"),
        ):
            monkeypatch.setattr(service, attribute, lambda: timestamp)
        assert (await upload(verifier, parent)).status_code == 409
        factory, settings = runtime(verifier)
        claim = await render.claim_job(factory, settings)
        content, format_name, count = await render.source_bytes(factory, settings, claim)
        assert (content, format_name, count) == (picture(), "PNG", 1)
        assert await finish(factory, settings, claim, await raster())
        assert not (await view(owner, parent, True))["visit_completed"]


async def test_changed_scan_or_derivative_receipt_fails_closed(auth_env, monkeypatch):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        assert await render.run_one(factory, settings)
        async with auth_env.engine.begin() as db:
            await db.execute(update(VisitPhotoDerivative).values(width=1))
        async with AsyncSession(auth_env.engine) as db:
            assert await render.history_findings(db) > 0
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 503
        async with auth_env.engine.begin() as db:
            await db.execute(update(VisitPhotoScanAttempt).values(receipt_digest="a" * 64))
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 503


async def test_uncertain_commit_retains_committed_bytes_and_generation(auth_env, monkeypatch):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        parent, _ = await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        claim = await render.claim_job(factory, settings)
        result = await raster()
        original = AsyncSessionTransaction.__aexit__

        async def uncertain(transaction, *args):
            ready = any(
                isinstance(a, VisitPhotoRenderAttempt) and a.outcome == "ready"
                for a in transaction.session.identity_map.values()
            )
            value = await original(transaction, *args)
            if ready:
                raise SQLAlchemyError("Synthetic committed acknowledgement lost")
            return value

        with monkeypatch.context() as scoped:
            scoped.setattr(AsyncSessionTransaction, "__aexit__", uncertain)
            with pytest.raises(SQLAlchemyError):
                await finish(factory, settings, claim, result)
        assert (await state(auth_env))[0].status == "ready"
        assert len(list(evidence_storage.derivative_directory(settings).glob("*.webp"))) == 1
        assert not await finish(factory, settings, claim, result)
        assert (await view(verifier, parent))["items"][0]["preparation_state"] == "ready"


async def test_additive_backfill_and_downgrade_preserve_originals_and_history(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**SETTINGS) as owner,
        auth_env.client(**SETTINGS) as admin,
        auth_env.client(**SETTINGS) as verifier,
    ):
        await prepared(auth_env, owner, admin, verifier, monkeypatch)
        factory, settings = runtime(verifier)
        async with auth_env.engine.begin() as db:
            await db.execute(delete(VisitPhotoRenderJob))
        await migrate(auth_env.database_url, "downgrade", "0028_visit_photo_scans")
        await migrate(auth_env.database_url, "upgrade", "head")
        await migrate(auth_env.database_url, "check")
        assert (await state(auth_env))[0].status == "pending"
        assert await render.run_one(factory, settings)
        with pytest.raises(
            RuntimeError, match="Refusing to discard retained visit-photo raster attempts"
        ):
            await migrate(auth_env.database_url, "downgrade", "0028_visit_photo_scans")
        assert len(list(evidence.quarantine_directory(settings).glob("*.quarantine"))) == 1
