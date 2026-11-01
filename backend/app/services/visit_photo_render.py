"""Exact-receipt private visit rasters. Preparation never grants a reader."""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from fastapi import HTTPException
from sqlalchemy import and_, or_, select, text

from app.integrations.media_scanner import MediaFailure
from app.models.property import Property
from app.models.visit_photo import VisitPhoto
from app.models.visit_photo_render import (
    VisitPhotoDerivative,
    VisitPhotoRenderAttempt,
    VisitPhotoRenderJob,
)
from app.models.visit_photo_scan import VisitPhotoScanJob
from app.services import evidence, evidence_render, evidence_scan
from app.services import visit_photo_scan as scan
from app.services.evidence_access import digest
from app.services.evidence_raster import validate_pages
from app.services.evidence_storage import store_pages

MAX_ATTEMPTS = 3
LEASE_SECONDS = 120
RECEIPT_FIELDS = (
    "token",
    "photo_id",
    "source_scan_token",
    "photo_version",
    "source_digest",
    "number",
    "outcome",
    "started_at",
    "finished_at",
    "renderer",
    "total_bytes",
    "authorized_until",
    "error_code",
)
PAGE_FIELDS = (
    "id",
    "generation_token",
    "ordinal",
    "byte_size",
    "width",
    "height",
    "content_digest",
)


def now():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Claim:
    photo_id: uuid.UUID
    token: uuid.UUID


def seal(attempt, page=None):
    return digest(
        [
            {key: getattr(attempt, key) for key in RECEIPT_FIELDS},
            {key: getattr(page, key) for key in PAGE_FIELDS} if page else None,
        ]
    )


async def enqueue(db, row, receipt):
    if await db.get(VisitPhotoRenderJob, row.id) is None:
        db.add(
            VisitPhotoRenderJob(
                photo_id=row.id,
                source_scan_token=receipt.token,
                photo_version=row.version,
                source_digest=row.source_digest,
                status="pending",
                version=1,
                attempts=0,
                available_at=receipt.finished_at,
                updated_at=receipt.finished_at,
            )
        )


def end_attempt(job, attempt, status, *, error=None, renderer=None, page=None, until=None):
    attempt.outcome, attempt.finished_at, attempt.error_code = status, now(), error
    attempt.renderer = renderer if status == "ready" else None
    attempt.total_bytes = page.byte_size if status == "ready" else None
    attempt.authorized_until = until if status == "ready" else None
    attempt.receipt_digest = seal(attempt, page if status == "ready" else None)
    job.status, job.updated_at = status, now()
    job.version += 1
    job.lease_token = job.lease_until = None
    job.ready_token = attempt.token if status == "ready" else None


async def validate_history(db, row, job):
    scan_job = await db.get(VisitPhotoScanJob, row.id)
    scans = await scan.validate_history(db, row, scan_job)
    if job is None:
        if any(a.outcome == "scanned" for a in scans):
            raise HTTPException(503, "Visit-photo preparation history is unavailable.")
        return []
    receipt = next((a for a in scans if a.token == job.source_scan_token), None)
    attempts = list(
        (
            await db.scalars(
                select(VisitPhotoRenderAttempt)
                .where(VisitPhotoRenderAttempt.photo_id == row.id)
                .order_by(VisitPhotoRenderAttempt.number)
                .limit(4)
            )
        ).all()
    )
    valid = bool(
        receipt
        and receipt.outcome == "scanned"
        and receipt.scanned_digest == row.content_digest
        and receipt.photo_version == job.photo_version
        and job.source_digest == row.source_digest
        and (
            row.state == "quarantined"
            and row.version == job.photo_version
            or row.state != "quarantined"
            and job.status == "cancelled"
        )
        and [a.number for a in attempts] == list(range(1, job.attempts + 1))
        and (job.status != "pending" or job.attempts == 0)
        and receipt.number == scan_job.attempts
    )
    for index, attempt in enumerate(attempts):
        page = await db.scalar(
            select(VisitPhotoDerivative).where(
                VisitPhotoDerivative.generation_token == attempt.token
            )
        )
        valid = bool(
            valid
            and attempt.photo_version == job.photo_version
            and attempt.source_scan_token == job.source_scan_token
            and attempt.source_digest == job.source_digest
            and receipt.finished_at <= attempt.started_at
            and (
                not index
                or attempts[index - 1].finished_at is not None
                and attempts[index - 1].finished_at <= attempt.started_at
            )
        )
        if attempt.outcome == "running":
            valid = bool(
                valid
                and job.status == "running"
                and job.lease_token == attempt.token
                and attempt.number == job.attempts
                and attempt.receipt_digest is None
                and page is None
            )
        else:
            valid = bool(
                valid
                and attempt.receipt_digest == seal(attempt, page)
                and attempt.finished_at is not None
                and attempt.started_at <= attempt.finished_at
            )
        if attempt.outcome == "ready":
            valid = bool(
                valid
                and page
                and page.ordinal == 1
                and attempt.renderer == "Pillow/13.0.0"
                and attempt.total_bytes == page.byte_size
                and attempt.authorized_until is not None
                and attempt.finished_at < attempt.authorized_until
            )
        elif page:
            valid = False
    if job.status in {"running", "retry", "ready"}:
        valid = bool(valid and attempts and attempts[-1].outcome == job.status)
    if job.status == "ready":
        valid = bool(valid and job.ready_token == attempts[-1].token)
    if job.status == "failed":
        valid = bool(valid and attempts and attempts[-1].outcome in {"failed", "interrupted"})
    if not valid:
        raise HTTPException(503, "Visit-photo preparation history is unavailable.")
    return attempts


async def cancel(db, row):
    job = await db.get(VisitPhotoRenderJob, row.id, with_for_update=True, populate_existing=True)
    attempts = await validate_history(db, row, job)
    if job is None or job.status == "cancelled":
        return
    if job.status == "running":
        end_attempt(job, attempts[-1], "cancelled")
    else:
        job.status, job.ready_token, job.updated_at = "cancelled", None, now()
        job.version += 1


async def claim_job(factory, settings):
    async with factory() as db, db.begin():
        if not await scan.runtime(db, settings) or settings.media_scanner != "clamav":
            return None
        timestamp = now()
        job = await db.scalar(
            select(VisitPhotoRenderJob)
            .where(
                or_(
                    and_(
                        VisitPhotoRenderJob.status.in_(("pending", "retry")),
                        VisitPhotoRenderJob.available_at <= timestamp,
                    ),
                    and_(
                        VisitPhotoRenderJob.status == "running",
                        VisitPhotoRenderJob.lease_until <= timestamp,
                    ),
                )
            )
            .order_by(VisitPhotoRenderJob.available_at, VisitPhotoRenderJob.photo_id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        row = await db.get(VisitPhoto, job.photo_id)
        attempts = await validate_history(db, row, job)
        if job.status == "running":
            end_attempt(job, attempts[-1], "interrupted", error="lease_expired")
        if job.attempts >= MAX_ATTEMPTS:
            job.status, job.updated_at = "failed", timestamp
            return None
        job.attempts += 1
        job.version += 1
        job.status, job.updated_at = "running", timestamp
        job.lease_token, job.lease_until = (
            uuid.uuid4(),
            timestamp + timedelta(seconds=LEASE_SECONDS),
        )
        db.add(
            VisitPhotoRenderAttempt(
                token=job.lease_token,
                photo_id=row.id,
                source_scan_token=job.source_scan_token,
                photo_version=job.photo_version,
                source_digest=job.source_digest,
                number=job.attempts,
                outcome="running",
                started_at=timestamp,
            )
        )
        return Claim(row.id, job.lease_token)


async def locked_context(db, settings, claim):
    context = await scan.source_context(db, settings, claim.photo_id)
    if context is None:
        return None
    row, valid, until = context
    scan_job = await db.get(VisitPhotoScanJob, row.id, with_for_update=True, populate_existing=True)
    job = await db.get(VisitPhotoRenderJob, row.id, with_for_update=True, populate_existing=True)
    attempts = await validate_history(db, row, job)
    attempt = next((a for a in attempts if a.token == claim.token), None)
    if (
        job is None
        or job.status != "running"
        or attempt is None
        or job.lease_token != claim.token
        or attempt.outcome != "running"
        or now() >= job.lease_until
    ):
        return None
    valid = bool(valid and settings.media_scanner == "clamav" and scan_job.status == "scanned")
    return row, job, attempt, valid, min(until, job.lease_until) if until else None


async def source_bytes(factory, settings, claim):
    async with factory() as db, db.begin():
        context = await locked_context(db, settings, claim)
        if context is None or not context[3]:
            raise MediaFailure("context_unavailable", permanent=True)
        row = context[0]
        content = await to_thread.run_sync(
            evidence_scan.read_original, settings, row.id, row.byte_size, row.content_digest
        )
        if now() >= context[4]:
            raise MediaFailure("context_unavailable", permanent=True)
        return content, row.document_format, 1


async def finish_job(factory, settings, claim, *, renderer=None, pages=None, failure=None):
    created, commit_attempted = [], False
    try:
        async with factory() as db, db.begin():
            context = await locked_context(db, settings, claim)
            if context is None:
                return False
            row, job, attempt, valid, until = context
            if not valid:
                end_attempt(job, attempt, "cancelled", error="context_unavailable")
            elif failure:
                status = "failed" if failure.permanent or job.attempts >= MAX_ATTEMPTS else "retry"
                code = (
                    failure.code
                    if re.fullmatch(r"[a-z_]{1,32}", failure.code)
                    else "raster_unavailable"
                )
                end_attempt(job, attempt, status, error=code)
                if status == "retry":
                    job.available_at = now() + timedelta(seconds=30 * 2 ** (job.attempts - 1))
            else:
                validate_pages(renderer, pages, row.document_format, 1)
                owner_id = await db.scalar(
                    select(Property.owner_id).where(Property.id == row.property_id)
                )
                total = sum(p.metadata.byte_size for p in pages)
                if (
                    await evidence.retained_bytes(db, owner_id) + total
                    > settings.evidence_retained_bytes_limit
                ):
                    end_attempt(job, attempt, "failed", error="retention_limit")
                else:
                    await db.execute(
                        text("SELECT pg_advisory_xact_lock(:key)"), {"key": evidence.STORAGE_LOCK}
                    )
                    key = uuid.uuid4()
                    await to_thread.run_sync(store_pages, settings, pages, [key], created)
                    page = VisitPhotoDerivative(
                        id=key, generation_token=attempt.token, **pages[0].metadata.model_dump()
                    )
                    db.add(page)
                    end_attempt(job, attempt, "ready", renderer=renderer, page=page, until=until)
            if job.status == "ready" and now() >= until:
                raise MediaFailure("context_unavailable", permanent=True)
            await db.flush()
            if job.status == "ready" and now() >= until:
                raise MediaFailure("context_unavailable", permanent=True)
            ready = job.status == "ready"
            commit_attempted = True
        return bool(ready and now() < until)
    finally:
        if not commit_attempted:
            for path in created:
                await to_thread.run_sync(path.unlink, True)
        # No cleanup after a commit attempt: its acknowledgement can be uncertain.


async def run_one(factory, settings):
    claim = await claim_job(factory, settings)
    if claim is None:
        return False
    try:
        content, format_name, count = await source_bytes(factory, settings, claim)
        renderer, pages = await evidence_render.convert_bytes(content, format_name, count)
        await finish_job(factory, settings, claim, renderer=renderer, pages=pages)
    except MediaFailure as failure:
        await finish_job(factory, settings, claim, failure=failure)
    except HTTPException as failure:
        if failure.status_code != 409:
            raise
        await finish_job(
            factory, settings, claim, failure=MediaFailure("retention_limit", permanent=True)
        )
    except OSError, ValueError, TimeoutError:
        await finish_job(factory, settings, claim, failure=MediaFailure("raster_unavailable"))
    return True


async def status(db, row, visit, consent, policy, mode, settings):
    job = await db.get(VisitPhotoRenderJob, row.id, with_for_update=True, populate_existing=True)
    await validate_history(db, row, job)
    if row.state != "quarantined" or job and job.status == "cancelled":
        return "cancelled"
    if not scan.current(row, visit, consent, policy, mode) or settings.media_scanner != "clamav":
        return "stale" if job else "awaiting_scan"
    return job.status if job else "awaiting_scan"


async def history_findings(db):
    failures = 0
    for row in (await db.scalars(select(VisitPhoto))).all():
        try:
            await validate_history(db, row, await db.get(VisitPhotoRenderJob, row.id))
        except HTTPException:
            failures += 1
    return failures
