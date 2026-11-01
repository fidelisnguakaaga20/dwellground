"""Guarded exact-byte scans with leases; no rendering, file access or findings."""

import hashlib
import re
import stat
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from sqlalchemy import and_, or_, select

from app.core.permissions import permissions_for
from app.integrations.media_scanner import MediaFailure, scan_bytes
from app.models.auth import User
from app.models.evidence import EvidenceDocument
from app.models.evidence_policy import EvidencePolicyRevision
from app.models.evidence_scan import EvidenceScanAttempt, EvidenceScanJob
from app.models.property import Property
from app.services import evidence, evidence_policy
from app.services.auth import roles_for

MAX_ATTEMPTS = 5
LEASE_SECONDS = 120
VERSION_PATTERN = r"ClamAV [A-Za-z0-9.+_-]+/[0-9]+/[A-Za-z0-9 :+_-]+"


def now():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Claim:
    document_id: uuid.UUID
    token: uuid.UUID


def deadline(row, policy):
    values = evidence_policy.values(policy)
    rule = next(rule for rule in values.rules if rule.category == row.purpose)
    return min(values.valid_until, row.created_at + timedelta(days=rule.raw_retention_days))


def current(row, parent, digest, policy):
    return (
        row.state == "quarantined"
        and parent.state == "draft"
        and evidence.policy_current(policy)
        and row.policy_version == policy.version
        and row.context_digest == digest
        and now() < deadline(row, policy)
    )


def end_attempt(job, attempt, status, *, error=None, scanner_version=None, digest=None):
    timestamp = now()
    attempt.outcome = status
    attempt.finished_at = timestamp
    attempt.error_code = error
    attempt.scanner_version = scanner_version
    attempt.scanned_digest = digest
    job.status = status
    job.version += 1
    job.lease_token = job.lease_until = None
    job.updated_at = timestamp


async def cancel(database, document_id):
    job = await database.scalar(
        select(EvidenceScanJob).where(EvidenceScanJob.document_id == document_id).with_for_update()
    )
    from app.services.evidence_render import cancel as cancel_render

    if job is None or job.status == "cancelled":
        await cancel_render(database, document_id)
        return
    if job.lease_token is not None:
        attempt = await database.get(EvidenceScanAttempt, job.lease_token, with_for_update=True)
        end_attempt(job, attempt, "cancelled")
    else:
        job.status = "cancelled"
        job.version += 1
        job.updated_at = now()
    await cancel_render(database, document_id)


async def claim_job(factory, settings):
    async with factory() as database, database.begin():
        if not await evidence.synthetic_runtime(database, settings):
            return None
        timestamp = now()
        job = await database.scalar(
            select(EvidenceScanJob)
            .where(
                or_(
                    and_(
                        EvidenceScanJob.status.in_(("pending", "retry")),
                        EvidenceScanJob.available_at <= timestamp,
                    ),
                    and_(
                        EvidenceScanJob.status == "running",
                        EvidenceScanJob.lease_until <= timestamp,
                    ),
                )
            )
            .order_by(EvidenceScanJob.available_at, EvidenceScanJob.document_id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        if job.lease_token is not None:
            attempt = await database.get(EvidenceScanAttempt, job.lease_token, with_for_update=True)
            end_attempt(job, attempt, "interrupted", error="lease_expired")
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            job.updated_at = now()
            return None
        job.attempts += 1
        job.status = "running"
        job.version += 1
        job.lease_token = uuid.uuid4()
        job.lease_until = timestamp + timedelta(seconds=LEASE_SECONDS)
        job.updated_at = timestamp
        database.add(
            EvidenceScanAttempt(
                token=job.lease_token,
                document_id=job.document_id,
                number=job.attempts,
                started_at=timestamp,
            )
        )
        return Claim(job.document_id, job.lease_token)


async def locked_context(database, settings, claim):
    candidate = (
        await database.execute(
            select(EvidenceDocument.property_id, Property.owner_id)
            .join(Property, Property.id == EvidenceDocument.property_id)
            .where(EvidenceDocument.id == claim.document_id)
        )
    ).first()
    if candidate is None:
        return None
    # Owner mutations/closure share this order. Policy writers never lock owners/jobs.
    owner = await database.scalar(
        select(User).where(User.id == candidate.owner_id).with_for_update()
    )
    parent = await database.scalar(
        select(Property).where(Property.id == candidate.property_id).with_for_update()
    )
    digest, policy = await evidence.binding(database, owner, parent, settings)
    row = await database.scalar(
        select(EvidenceDocument).where(EvidenceDocument.id == claim.document_id).with_for_update()
    )
    job = await database.scalar(
        select(EvidenceScanJob)
        .where(EvidenceScanJob.document_id == claim.document_id)
        .with_for_update()
    )
    attempt = await database.get(EvidenceScanAttempt, claim.token, with_for_update=True)
    roles = await roles_for(database, owner)
    runtime = await evidence.synthetic_runtime(database, settings)
    if (
        job is None
        or attempt is None
        or job.status != "running"
        or job.lease_token != claim.token
        or job.lease_until <= now()
        or attempt.outcome != "running"
    ):
        return None
    valid = (
        runtime
        and owner.status == "active"
        and owner.email_verified_at is not None
        and owner.email.rsplit("@", 1)[-1] in {"example.com", "example.net", "example.org"}
        and "properties:own" in permissions_for(roles)
        and row.version == job.document_version
        and current(row, parent, digest, policy)
    )
    return row, job, attempt, valid, parent, digest, policy


async def source_bytes(factory, settings, claim):
    async with factory() as database, database.begin():
        context = await locked_context(database, settings, claim)
        if context is None:
            raise MediaFailure("lease_unavailable", permanent=True)
        row, _, _, valid, *_ = context
        if not valid:
            raise MediaFailure("context_unavailable", permanent=True)
        size, digest = row.byte_size, row.content_digest
    return await to_thread.run_sync(read_original, settings, claim.document_id, size, digest)


def read_original(settings, identity, size, digest):
    """Bounded exact-byte read shared by separate evidence/visit scan contexts."""
    path = evidence.quarantine_directory(settings) / f"{identity.hex}.quarantine"
    try:
        info = path.lstat()
    except FileNotFoundError:
        raise MediaFailure("source_missing", permanent=True) from None
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise MediaFailure("source_unavailable", permanent=True)
    with path.open("rb") as source:
        import os

        opened = os.fstat(source.fileno())
        if (info.st_dev, info.st_ino) != (opened.st_dev, opened.st_ino):
            raise MediaFailure("source_changed", permanent=True)
        content = source.read(evidence.MAX_BYTES + 1)
    if len(content) != size or hashlib.sha256(content).hexdigest() != digest:
        raise MediaFailure("source_changed", permanent=True)
    return content


async def finish_job(factory, settings, claim, *, scanner_version=None, digest=None, failure=None):
    async with factory() as database, database.begin():
        context = await locked_context(database, settings, claim)
        if context is None:
            return False
        row, job, attempt, valid, parent, context_digest, policy = context
        lease_until = job.lease_until
        if not valid:
            status, code = "cancelled", "context_unavailable"
        elif failure is not None:
            status = (
                "blocked"
                if failure.blocked
                else "rejected"
                if failure.rejected
                else "failed"
                if failure.permanent or job.attempts >= MAX_ATTEMPTS
                else "retry"
            )
            code = failure.code
        elif (
            not isinstance(scanner_version, str)
            or len(scanner_version) > 160
            or re.fullmatch(VERSION_PATTERN, scanner_version) is None
            or digest != row.content_digest
        ):
            status, code = "failed", "receipt_invalid"
        else:
            status, code = "scanned", None
        end_attempt(
            job,
            attempt,
            status,
            error=code,
            scanner_version=scanner_version if status == "scanned" else None,
            digest=digest if status == "scanned" else None,
        )
        if status == "retry":
            job.available_at = now() + timedelta(seconds=min(900, 30 * 2 ** (job.attempts - 1)))
        await database.flush()
        # Flushing/locks can cross a policy/retention/lease deadline.
        if status == "scanned" and (
            not current(row, parent, context_digest, policy) or lease_until <= now()
        ):
            end_attempt(job, attempt, "cancelled", error="deadline_elapsed")
        if job.status == "scanned":
            from app.services.evidence_render import enqueue

            await enqueue(database, row, attempt.token)
        return job.status == "scanned"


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
            digest=hashlib.sha256(content).hexdigest(),
        )
    except MediaFailure as error:
        await finish_job(factory, settings, claim, failure=error)
    except OSError, ValueError, TimeoutError:
        await finish_job(factory, settings, claim, failure=MediaFailure("scan_unavailable"))
    # Connection/commit uncertainty propagates. A lease or committed receipt survives.
    return True


async def history_findings(database):
    failures = 0
    docs = list((await database.scalars(select(EvidenceDocument))).all())
    for row in docs:
        job = await database.get(EvidenceScanJob, row.id)
        if job is None:
            failures += 1
            continue
        attempts = list(
            (
                await database.scalars(
                    select(EvidenceScanAttempt)
                    .where(EvidenceScanAttempt.document_id == row.id)
                    .order_by(EvidenceScanAttempt.number)
                )
            ).all()
        )
        source_policy = await database.get(EvidencePolicyRevision, row.policy_version)
        if [a.number for a in attempts] != list(range(1, job.attempts + 1)):
            failures += 1
        if row.state != "quarantined" and job.status != "cancelled":
            failures += 1
        if row.state == "quarantined" and job.document_version != row.version:
            failures += 1
        for a in attempts:
            if a.outcome == "running" and (job.status != "running" or a.token != job.lease_token):
                failures += 1
            if a.outcome == "scanned" and (
                a.scanned_digest != row.content_digest
                or not re.fullmatch(VERSION_PATTERN, a.scanner_version)
                or source_policy is None
                or not row.created_at
                <= a.started_at
                <= a.finished_at
                < deadline(row, source_policy)
            ):
                failures += 1
        if job.status == "pending" and job.attempts != 0:
            failures += 1
        if job.status == "running" and (not attempts or attempts[-1].token != job.lease_token):
            failures += 1
        if job.status == "failed" and (
            not attempts or attempts[-1].outcome not in {"failed", "interrupted"}
        ):
            failures += 1
        if job.status in {"running", "scanned", "retry", "blocked", "rejected"} and (
            not attempts or attempts[-1].outcome != job.status
        ):
            failures += 1
    return failures
