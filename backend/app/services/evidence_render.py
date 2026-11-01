"""Private raster processing bound to exact scan receipts and current context."""

import asyncio
import hashlib
import os
import re
import stat
import sys
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, text

from app.core.config import BACKEND_DIRECTORY
from app.core.permissions import permissions_for
from app.integrations.media_scanner import MediaFailure
from app.models.auth import User
from app.models.evidence import EvidenceDocument
from app.models.evidence_policy import EvidencePolicyRevision
from app.models.evidence_render import (
    EvidenceDerivativePage,
    EvidenceRenderAttempt,
    EvidenceRenderJob,
)
from app.models.evidence_scan import EvidenceScanAttempt, EvidenceScanJob
from app.models.property import Property
from app.services import evidence, evidence_scan
from app.services.auth import roles_for
from app.services.evidence_raster import MAX_OUTPUT_BYTES, parse_bundle, validate_pages
from app.services.evidence_storage import store_pages

MAX_ATTEMPTS = 3
LEASE_SECONDS = 120


def now():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Claim:
    document_id: uuid.UUID
    token: uuid.UUID


async def enqueue(database, row, scan_token):
    if await database.get(EvidenceRenderJob, row.id) is None:
        database.add(
            EvidenceRenderJob(
                document_id=row.id, document_version=row.version, source_scan_token=scan_token
            )
        )


def end_attempt(job, attempt, status, *, error=None, renderer=None, pages=None):
    timestamp = now()
    attempt.outcome, attempt.finished_at, attempt.error_code = status, timestamp, error
    attempt.renderer = renderer if status == "ready" else None
    attempt.page_count = len(pages) if status == "ready" else None
    attempt.total_bytes = sum(p.metadata.byte_size for p in pages) if status == "ready" else None
    job.status, job.updated_at = status, timestamp
    job.version += 1
    job.lease_token = job.lease_until = None
    job.ready_token = attempt.token if status == "ready" else None


async def cancel(database, document_id):
    job = await database.scalar(
        select(EvidenceRenderJob)
        .where(EvidenceRenderJob.document_id == document_id)
        .with_for_update()
    )
    if job is None or job.status == "cancelled":
        return
    if job.status == "running":
        attempt = await database.get(EvidenceRenderAttempt, job.lease_token, with_for_update=True)
        end_attempt(job, attempt, "cancelled")
    else:
        job.status, job.ready_token = "cancelled", None
        job.updated_at = now()
        job.version += 1


async def claim_job(factory, settings):
    async with factory() as database, database.begin():
        if not await evidence.synthetic_runtime(database, settings):
            return None
        timestamp = now()
        job = await database.scalar(
            select(EvidenceRenderJob)
            .where(
                or_(
                    and_(
                        EvidenceRenderJob.status.in_(("pending", "retry")),
                        EvidenceRenderJob.available_at <= timestamp,
                    ),
                    and_(
                        EvidenceRenderJob.status == "running",
                        EvidenceRenderJob.lease_until <= timestamp,
                    ),
                )
            )
            .order_by(EvidenceRenderJob.available_at, EvidenceRenderJob.document_id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        if job.status == "running":
            attempt = await database.get(
                EvidenceRenderAttempt, job.lease_token, with_for_update=True
            )
            end_attempt(job, attempt, "interrupted", error="lease_expired")
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            return None
        job.status = "running"
        job.attempts += 1
        job.version += 1
        job.lease_token = uuid.uuid4()
        job.lease_until = timestamp + timedelta(seconds=LEASE_SECONDS)
        job.updated_at = timestamp
        database.add(
            EvidenceRenderAttempt(
                token=job.lease_token,
                document_id=job.document_id,
                number=job.attempts,
                started_at=timestamp,
            )
        )
        return Claim(job.document_id, job.lease_token)


def scan_matches(row, scan_job, receipt, token):
    return (
        scan_job is not None
        and scan_job.status == "scanned"
        and receipt is not None
        and receipt.token == token
        and receipt.document_id == row.id
        and receipt.number == scan_job.attempts
        and receipt.outcome == "scanned"
        and receipt.scanned_digest == row.content_digest
        and scan_job.document_version == row.version
        and isinstance(receipt.scanner_version, str)
        and re.fullmatch(evidence_scan.VERSION_PATTERN, receipt.scanner_version) is not None
        and receipt.finished_at is not None
        and row.created_at <= receipt.started_at <= receipt.finished_at <= now()
    )


async def owner_status(database, row, parent, digest, policy, settings):
    job = await database.get(EvidenceRenderJob, row.id)
    if job is None:
        return "unavailable", None
    receipt = await database.get(EvidenceScanAttempt, job.source_scan_token)
    scan_job = await database.get(EvidenceScanJob, row.id)
    attempt = (
        await database.get(EvidenceRenderAttempt, job.ready_token) if job.ready_token else None
    )
    pages = []
    if attempt is not None:
        pages = list(
            (
                await database.scalars(
                    select(EvidenceDerivativePage)
                    .where(EvidenceDerivativePage.generation_token == attempt.token)
                    .order_by(EvidenceDerivativePage.ordinal)
                )
            ).all()
        )
    if row.state != "quarantined" or job.status == "cancelled":
        return "cancelled", None
    if (
        not evidence_scan.current(row, parent, digest, policy)
        or settings.media_scanner != "clamav"
        or row.version != job.document_version
        or not scan_matches(row, scan_job, receipt, job.source_scan_token)
        or receipt.finished_at >= evidence_scan.deadline(row, policy)
    ):
        return "stale", None
    if job.status == "ready":
        valid = (
            attempt is not None
            and attempt.outcome == "ready"
            and attempt.document_id == row.id
            and attempt.number == job.attempts
            and attempt.page_count == len(pages)
            and [p.ordinal for p in pages] == list(range(1, (row.pages or 1) + 1))
            and attempt.total_bytes == sum(p.byte_size for p in pages)
            and sum(p.width * p.height for p in pages) <= 24_000_000
        )
        return ("ready", len(pages)) if valid else ("stale", None)
    return job.status, None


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
    scan_job = await database.get(EvidenceScanJob, row.id, with_for_update=True)
    job = await database.get(EvidenceRenderJob, row.id, with_for_update=True)
    attempt = await database.get(EvidenceRenderAttempt, claim.token, with_for_update=True)
    if (
        job is None
        or attempt is None
        or job.status != "running"
        or job.lease_token != claim.token
        or attempt.outcome != "running"
    ):
        return None
    receipt = await database.get(EvidenceScanAttempt, job.source_scan_token)
    roles = await roles_for(database, owner)
    runtime = await evidence.synthetic_runtime(database, settings)
    if job.lease_until <= now():
        return None
    valid = (
        runtime
        and settings.media_scanner == "clamav"
        and owner.status == "active"
        and owner.email_verified_at is not None
        and owner.email.rsplit("@", 1)[-1] in {"example.com", "example.net", "example.org"}
        and "properties:own" in permissions_for(roles)
        and row.version == job.document_version
        and scan_matches(row, scan_job, receipt, job.source_scan_token)
        and evidence_scan.current(row, parent, digest, policy)
        and receipt.finished_at < evidence_scan.deadline(row, policy)
    )
    return row, job, attempt, valid, parent, digest, policy


async def source_bytes(factory, settings, claim):
    async with factory() as database, database.begin():
        context = await locked_context(database, settings, claim)
        if context is None or not context[3]:
            raise MediaFailure("context_unavailable", permanent=True)
        row = context[0]
        size, digest = row.byte_size, row.content_digest
        format_name, count = row.document_format, row.pages or 1
    path = evidence.quarantine_directory(settings) / f"{claim.document_id.hex}.quarantine"

    def read():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise MediaFailure("source_unavailable", permanent=True)
        with path.open("rb") as source:
            actual = os.fstat(source.fileno())
            if (info.st_dev, info.st_ino) != (actual.st_dev, actual.st_ino):
                raise MediaFailure("source_changed", permanent=True)
            content = source.read(evidence.MAX_BYTES + 1)
        if len(content) != size or hashlib.sha256(content).hexdigest() != digest:
            raise MediaFailure("source_changed", permanent=True)
        return content

    return await to_thread.run_sync(read), format_name, count


async def convert_bytes(content, document_format, count):
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG"}
    }
    environment["PYTHONPATH"] = str(BACKEND_DIRECTORY)
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.jobs.document_transform",
        cwd=BACKEND_DIRECTORY.parent,
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        creationflags=0x08000000 if os.name == "nt" else 0,
    )

    async def feed():
        try:
            process.stdin.write(content)
            await process.stdin.drain()
        except BrokenPipeError, ConnectionResetError:
            pass
        finally:
            process.stdin.close()

    feeder = asyncio.create_task(feed())
    try:
        async with asyncio.timeout(45):
            output = bytearray()
            while chunk := await process.stdout.read(
                min(65536, MAX_OUTPUT_BYTES + 1 - len(output))
            ):
                output.extend(chunk)
                if len(output) > MAX_OUTPUT_BYTES:
                    raise MediaFailure("raster_output_limit", permanent=True)
            await feeder
            await process.wait()
            if process.returncode != 0:
                raise MediaFailure("raster_rejected", permanent=True)
        return parse_bundle(bytes(output), document_format, count)
    except ValueError, zipfile.BadZipFile:
        raise MediaFailure("raster_invalid", permanent=True) from None
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()
        if not feeder.done():
            feeder.cancel()
        await asyncio.gather(feeder, return_exceptions=True)


async def finish_job(factory, settings, claim, *, renderer=None, pages=None, failure=None):
    created, commit_attempted = [], False
    try:
        async with factory() as database, database.begin():
            context = await locked_context(database, settings, claim)
            if context is None:
                return False
            row, job, attempt, valid, parent, digest, policy = context
            lease_until = job.lease_until
            if not valid:
                end_attempt(job, attempt, "cancelled", error="context_unavailable")
            elif failure is not None:
                status = "failed" if failure.permanent or job.attempts >= MAX_ATTEMPTS else "retry"
                end_attempt(job, attempt, status, error=failure.code)
                job.available_at = now() + timedelta(seconds=30 * 2 ** (job.attempts - 1))
            else:
                # Validate the protocol again at the trust boundary; workers do not
                # get to supply arbitrary DB page metadata or filenames.
                validate_pages(renderer, pages, row.document_format, row.pages or 1)
                total = sum(p.metadata.byte_size for p in pages)
                if (
                    await evidence.retained_bytes(database, parent.owner_id) + total
                    > settings.evidence_retained_bytes_limit
                ):
                    end_attempt(job, attempt, "failed", error="retention_limit")
                else:
                    await database.execute(
                        text("SELECT pg_advisory_xact_lock(:key)"), {"key": evidence.STORAGE_LOCK}
                    )
                    keys = [uuid.uuid4() for _ in pages]
                    await to_thread.run_sync(store_pages, settings, pages, keys, created)
                    for key, page in zip(keys, pages, strict=True):
                        database.add(
                            EvidenceDerivativePage(
                                id=key, generation_token=claim.token, **page.metadata.model_dump()
                            )
                        )
                    end_attempt(job, attempt, "ready", renderer=renderer, pages=pages)
            await database.flush()
            if job.status == "ready" and (
                lease_until <= now() or not evidence_scan.current(row, parent, digest, policy)
            ):
                # Roll back this definitely uncommitted generation; run_one then
                # finalizes cancellation on the still-current running lease.
                raise MediaFailure("context_unavailable", permanent=True)
            ready = job.status == "ready"
            commit_attempted = True
        return ready
    finally:
        if not commit_attempted:
            for path in created:
                await to_thread.run_sync(path.unlink, True)
        # On an uncertain commit, all possibly committed pages remain private.


async def run_one(factory, settings):
    claim = await claim_job(factory, settings)
    if claim is None:
        return False
    try:
        content, format_name, count = await source_bytes(factory, settings, claim)
        renderer, pages = await convert_bytes(content, format_name, count)
        await finish_job(factory, settings, claim, renderer=renderer, pages=pages)
    except MediaFailure as error:
        await finish_job(factory, settings, claim, failure=error)
    except OSError, ValueError, TimeoutError, HTTPException:
        await finish_job(factory, settings, claim, failure=MediaFailure("raster_unavailable"))
    return True


async def history_findings(database):
    failures = await database.scalar(
        select(func.count())
        .select_from(EvidenceScanJob)
        .outerjoin(EvidenceRenderJob, EvidenceRenderJob.document_id == EvidenceScanJob.document_id)
        .where(EvidenceScanJob.status == "scanned", EvidenceRenderJob.document_id.is_(None))
    )
    jobs = list((await database.scalars(select(EvidenceRenderJob))).all())
    for job in jobs:
        row = await database.get(EvidenceDocument, job.document_id)
        receipt = await database.get(EvidenceScanAttempt, job.source_scan_token)
        policy = await database.get(EvidencePolicyRevision, row.policy_version)
        attempts = list(
            (
                await database.scalars(
                    select(EvidenceRenderAttempt)
                    .where(EvidenceRenderAttempt.document_id == row.id)
                    .order_by(EvidenceRenderAttempt.number)
                )
            ).all()
        )
        if (
            receipt.document_id != row.id
            or receipt.outcome != "scanned"
            or receipt.scanned_digest != row.content_digest
            or [a.number for a in attempts] != list(range(1, job.attempts + 1))
        ):
            failures += 1
        if row.state != "quarantined" and job.status != "cancelled":
            failures += 1
        if row.state == "quarantined" and row.version != job.document_version:
            failures += 1
        for attempt in attempts:
            pages = list(
                (
                    await database.scalars(
                        select(EvidenceDerivativePage)
                        .where(EvidenceDerivativePage.generation_token == attempt.token)
                        .order_by(EvidenceDerivativePage.ordinal)
                    )
                ).all()
            )
            if attempt.outcome == "running" and (
                job.status != "running" or job.lease_token != attempt.token
            ):
                failures += 1
            if attempt.outcome == "ready":
                if (
                    [p.ordinal for p in pages] != list(range(1, (row.pages or 1) + 1))
                    or attempt.page_count != len(pages)
                    or attempt.total_bytes != sum(p.byte_size for p in pages)
                    or sum(p.width * p.height for p in pages) > 24_000_000
                    or not receipt.finished_at
                    <= attempt.started_at
                    <= attempt.finished_at
                    < evidence_scan.deadline(row, policy)
                ):
                    failures += 1
            elif pages:
                failures += 1
        if job.status == "pending" and job.attempts != 0:
            failures += 1
        if job.status == "failed" and (
            not attempts or attempts[-1].outcome not in {"failed", "interrupted"}
        ):
            failures += 1
        if job.status == "ready" and (
            not attempts or attempts[-1].outcome != "ready" or job.ready_token != attempts[-1].token
        ):
            failures += 1
        if job.status in {"running", "retry"} and (
            not attempts or attempts[-1].outcome != job.status
        ):
            failures += 1
    return failures
