"""Guarded independent visit scans; successful receipts grant no file access."""

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from app.integrations.media_scanner import MediaFailure, scan_bytes
from app.models.auth import User
from app.models.property import Property
from app.models.visit_photo import VisitPhoto, VisitPhotoConsent, VisitPhotoConsentEvent
from app.models.visit_photo_scan import VisitPhotoScanAttempt, VisitPhotoScanJob
from app.services import evidence, evidence_policy, evidence_scan, field_visit, visit_photo
from app.services.evidence_access import digest

MAX_ATTEMPTS = 5
LEASE_SECONDS = 120
RECEIPT_FIELDS = (
    "token",
    "photo_id",
    "photo_version",
    "source_digest",
    "number",
    "outcome",
    "started_at",
    "finished_at",
    "scanner_version",
    "scanned_digest",
    "error_code",
    "authorized_until",
)


def now():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Claim:
    photo_id: uuid.UUID
    token: uuid.UUID


def seal(attempt):
    return digest({key: getattr(attempt, key) for key in RECEIPT_FIELDS})


async def runtime(database, settings):
    return bool(
        settings.visit_photos_synthetic
        and settings.field_visits_synthetic
        and await evidence.synthetic_runtime(database, settings)
        and await field_visit.synthetic_mode(database, settings)
    )


def processing_deadline(row, policy, visit_deadline):
    if policy is None or visit_deadline is None:
        return None
    values = evidence_policy.values(policy)
    rule = next((r for r in values.rules if r.category == "visit_evidence"), None)
    return (
        min(
            values.valid_until,
            visit_deadline,
            row.created_at + timedelta(days=rule.raw_retention_days),
        )
        if rule
        else None
    )


def current(row, visit, consent, policy, mode):
    deadline = processing_deadline(row, policy, visit.deadline)
    return bool(
        mode
        and row.state == "quarantined"
        and consent
        and consent.action == "permitted"
        and consent.version == row.consent_version
        and consent.visit_version == visit.version
        and policy
        and consent.policy_version == policy.version
        and consent.policy_digest == policy.digest
        and evidence.policy_current(policy)
        and visit.state == "consented"
        and visit.effective_state in {"consented", "expired"}
        and deadline
        and now() < deadline
    )


async def enqueue(database, row):
    database.add(
        VisitPhotoScanJob(
            photo_id=row.id,
            photo_version=row.version,
            source_digest=row.source_digest,
            status="pending" if row.state == "quarantined" else "cancelled",
            version=1,
            attempts=0,
            available_at=row.created_at,
            updated_at=row.created_at,
        )
    )


def end_attempt(
    job,
    attempt,
    status,
    *,
    error=None,
    scanner_version=None,
    scanned_digest=None,
    authorized_until=None,
):
    attempt.outcome, attempt.finished_at, attempt.error_code = status, now(), error
    attempt.scanner_version = scanner_version if status == "scanned" else None
    attempt.scanned_digest = scanned_digest if status == "scanned" else None
    attempt.authorized_until = authorized_until if status == "scanned" else None
    attempt.receipt_digest = seal(attempt)
    job.status, job.updated_at = status, now()
    job.version += 1
    job.lease_token = job.lease_until = None


async def validate_history(database, row, job):
    attempts = list(
        (
            await database.scalars(
                select(VisitPhotoScanAttempt)
                .where(VisitPhotoScanAttempt.photo_id == row.id)
                .order_by(VisitPhotoScanAttempt.number)
                .limit(6)
            )
        ).all()
    )
    valid = (
        job is not None
        and job.source_digest == row.source_digest
        and [a.number for a in attempts] == list(range(1, job.attempts + 1))
        and (
            row.state == "quarantined"
            and job.photo_version == row.version
            or row.state != "quarantined"
            and job.status == "cancelled"
        )
        and (job.status != "pending" or job.attempts == 0)
    )
    for index, attempt in enumerate(attempts):
        valid = bool(
            valid
            and attempt.source_digest == job.source_digest
            and attempt.photo_version == job.photo_version
            and row.created_at <= attempt.started_at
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
            )
        else:
            valid = bool(
                valid
                and attempt.receipt_digest == seal(attempt)
                and attempt.finished_at is not None
                and attempt.started_at <= attempt.finished_at
            )
        if attempt.outcome == "scanned":
            valid = bool(
                valid
                and attempt.scanned_digest == row.content_digest
                and isinstance(attempt.scanner_version, str)
                and re.fullmatch(evidence_scan.VERSION_PATTERN, attempt.scanner_version)
                and attempt.authorized_until is not None
                and attempt.finished_at < attempt.authorized_until
            )
    if job and job.status in {"running", "retry", "blocked", "rejected", "scanned"}:
        valid = bool(valid and attempts and attempts[-1].outcome == job.status)
    if job and job.status == "failed":
        valid = bool(valid and attempts and attempts[-1].outcome in {"failed", "interrupted"})
    if not valid:
        raise HTTPException(503, "Visit-photo scan history is unavailable.")
    return attempts


async def cancel(database, row):
    job = await database.get(
        VisitPhotoScanJob, row.id, with_for_update=True, populate_existing=True
    )
    attempts = await validate_history(database, row, job)
    if job.status == "cancelled":
        return
    if job.status == "running":
        end_attempt(job, attempts[-1], "cancelled")
    else:
        job.status, job.updated_at = "cancelled", now()
        job.version += 1


async def claim_job(factory, settings):
    async with factory() as db, db.begin():
        if not await runtime(db, settings):
            return None
        timestamp = now()
        job = await db.scalar(
            select(VisitPhotoScanJob)
            .where(
                or_(
                    and_(
                        VisitPhotoScanJob.status.in_(("pending", "retry")),
                        VisitPhotoScanJob.available_at <= timestamp,
                    ),
                    and_(
                        VisitPhotoScanJob.status == "running",
                        VisitPhotoScanJob.lease_until <= timestamp,
                    ),
                )
            )
            .order_by(VisitPhotoScanJob.available_at, VisitPhotoScanJob.photo_id)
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
            VisitPhotoScanAttempt(
                token=job.lease_token,
                photo_id=job.photo_id,
                photo_version=job.photo_version,
                source_digest=job.source_digest,
                number=job.attempts,
                outcome="running",
                started_at=timestamp,
            )
        )
        return Claim(job.photo_id, job.lease_token)


async def source_context(db, settings, photo_id):
    candidate = (
        await db.execute(
            select(VisitPhoto.property_id, VisitPhotoConsentEvent.verifier_id)
            .join(
                VisitPhotoConsentEvent,
                and_(
                    VisitPhotoConsentEvent.property_id == VisitPhoto.property_id,
                    VisitPhotoConsentEvent.version == VisitPhoto.consent_version,
                ),
            )
            .where(VisitPhoto.id == photo_id)
        )
    ).first()
    if candidate is None:
        return None
    # Workers hold no session: explicitly establish the same verifier-before-owner order.
    verifier = await db.scalar(
        select(User).where(User.id == candidate.verifier_id).with_for_update(key_share=True)
    )
    owner_id = await db.scalar(
        select(Property.owner_id).where(Property.id == candidate.property_id)
    )
    await db.scalar(select(User).where(User.id == owner_id).with_for_update())
    await db.scalar(select(Property).where(Property.id == candidate.property_id).with_for_update())
    valid, until = False, None
    try:
        visit = (await field_visit.load(db, verifier, candidate.property_id, settings, False))[0]
        head = await db.get(
            VisitPhotoConsent, candidate.property_id, with_for_update=True, populate_existing=True
        )
        consent = await visit_photo.history(db, head) if head else None
        policy = await evidence_policy.current(db)
        mode = await runtime(db, settings)
        row = await db.get(VisitPhoto, photo_id, with_for_update=True, populate_existing=True)
        await visit_photo.photo_history(db, row)
        valid = current(row, visit, consent, policy, mode)
        until = processing_deadline(row, policy, visit.deadline)
    except HTTPException as failure:
        if failure.status_code not in {403, 404}:
            raise
        head = await db.get(
            VisitPhotoConsent, candidate.property_id, with_for_update=True, populate_existing=True
        )
        if head:
            await visit_photo.history(db, head)
        row = await db.get(VisitPhoto, photo_id, with_for_update=True, populate_existing=True)
        await visit_photo.photo_history(db, row)
    return row, valid, until


async def locked_context(db, settings, claim):
    context = await source_context(db, settings, claim.photo_id)
    if context is None:
        return None
    row, valid, until = context
    job = await db.get(VisitPhotoScanJob, row.id, with_for_update=True, populate_existing=True)
    attempts = await validate_history(db, row, job)
    attempt = next((a for a in attempts if a.token == claim.token), None)
    if (
        job.status != "running"
        or attempt is None
        or job.lease_token != claim.token
        or job.lease_until <= now()
        or attempt.outcome != "running"
    ):
        return None
    return row, job, attempt, valid, until


async def source_bytes(factory, settings, claim):
    async with factory() as db, db.begin():
        context = await locked_context(db, settings, claim)
        if context is None or not context[3]:
            raise MediaFailure("context_unavailable", permanent=True)
        row = context[0]
        size, content_digest = row.byte_size, row.content_digest
        content = await to_thread.run_sync(
            evidence_scan.read_original, settings, claim.photo_id, size, content_digest
        )
        if now() >= min(context[1].lease_until, context[4]):
            raise MediaFailure("context_unavailable", permanent=True)
        return content


async def finish_job(
    factory, settings, claim, *, scanner_version=None, scanned_digest=None, failure=None
):
    async with factory() as db, db.begin():
        context = await locked_context(db, settings, claim)
        if context is None:
            return False
        row, job, attempt, valid, until = context
        until = min(until, job.lease_until) if until else None
        if not valid:
            status, code = "cancelled", "context_unavailable"
        elif failure:
            status = (
                "blocked"
                if failure.blocked
                else "rejected"
                if failure.rejected
                else "failed"
                if failure.permanent or job.attempts >= MAX_ATTEMPTS
                else "retry"
            )
            code = (
                failure.code if re.fullmatch(r"[a-z_]{1,32}", failure.code) else "scan_unavailable"
            )
        elif (
            not isinstance(scanner_version, str)
            or len(scanner_version) > 160
            or re.fullmatch(evidence_scan.VERSION_PATTERN, scanner_version) is None
            or scanned_digest != row.content_digest
        ):
            status, code = "failed", "receipt_invalid"
        else:
            status, code = "scanned", None
        end_attempt(
            job,
            attempt,
            status,
            error=code,
            scanner_version=scanner_version,
            scanned_digest=scanned_digest,
            authorized_until=until,
        )
        if status == "retry":
            job.available_at = now() + timedelta(seconds=min(900, 30 * 2 ** (job.attempts - 1)))
        # Avoid flushing an invalid receipt if a boundary crossed during the decision itself.
        if status == "scanned" and now() >= until:
            end_attempt(job, attempt, "cancelled", error="deadline_elapsed")
        await db.flush()
        if job.status == "scanned" and now() >= until:
            end_attempt(job, attempt, "cancelled", error="deadline_elapsed")
        scanned = job.status == "scanned"
        if scanned:
            from app.services.visit_photo_render import enqueue

            await enqueue(db, row, attempt)
    # An acknowledgement after expiry is not a current success. Retained receipts remain facts.
    return bool(scanned and now() < until)


async def run_one(factory, settings):
    claim = await claim_job(factory, settings)
    if claim is None:
        return False
    try:
        content = await source_bytes(factory, settings, claim)
        version = await to_thread.run_sync(scan_bytes, settings, content)
        await finish_job(
            factory,
            settings,
            claim,
            scanner_version=version,
            scanned_digest=hashlib.sha256(content).hexdigest(),
        )
    except MediaFailure as error:
        await finish_job(factory, settings, claim, failure=error)
    except OSError, ValueError, TimeoutError:
        await finish_job(factory, settings, claim, failure=MediaFailure("scan_unavailable"))
    return True


async def status(database, row, visit, consent, policy, mode, settings):
    job = await database.get(
        VisitPhotoScanJob, row.id, with_for_update=True, populate_existing=True
    )
    await validate_history(database, row, job)
    if row.state != "quarantined" or job.status == "cancelled":
        return "cancelled"
    if not current(row, visit, consent, policy, mode):
        return "stale"
    if job.status == "scanned" and settings.media_scanner != "clamav":
        return "stale"
    return job.status


async def history_findings(database):
    failures = 0
    for row in (await database.scalars(select(VisitPhoto))).all():
        try:
            await visit_photo.photo_history(database, row)
            await validate_history(database, row, await database.get(VisitPhotoScanJob, row.id))
        except HTTPException:
            failures += 1
    return failures
