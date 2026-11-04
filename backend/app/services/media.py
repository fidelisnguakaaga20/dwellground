"""Leases, retry, exact-byte scanning and private derivative state transitions."""

import asyncio
import hashlib
import json
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from anyio import to_thread
from sqlalchemy import and_, func, or_, select

from app.core.config import BACKEND_DIRECTORY, Settings
from app.core.permissions import permissions_for
from app.integrations.media_scanner import MediaFailure, scan_bytes
from app.models.auth import User
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.models.property import Property
from app.schemas.photo import PhotoDetail, PhotoProcessing
from app.services.auth import roles_for
from app.services.photo import MAX_PHOTO_BYTES, quarantine_directory

MAX_ATTEMPTS = 5
LEASE_SECONDS = 180
MAX_DERIVATIVE_BYTES = 2 * 1024 * 1024


def photo_detail(photo, job=None):
    result = PhotoDetail.model_validate(photo)
    if job is None:
        return result
    preview = job.status == "ready" and photo.state == "quarantined"
    message = {
        "pending": "Waiting for private photo processing.",
        "running": "Photo scanning and processing are in progress.",
        "retry": "Processing was interrupted or unavailable. A retry is scheduled.",
        "blocked": "Processing is blocked. A working scanner and active owner are required.",
        "failed": "Processing could not finish. The original remains private.",
        "rejected": "The scanner rejected this photo. It cannot be previewed.",
        "ready": "Private preview ready. The original is never served.",
        "cancelled": "Processing was cancelled because this photo is no longer selected.",
    }[job.status]
    result.processing = PhotoProcessing(
        status=job.status,
        version=job.version,
        attempts=job.attempts,
        message=message,
        preview_available=preview,
        retry_available=photo.state == "quarantined"
        and job.status in {"blocked", "failed"}
        and job.attempts < MAX_ATTEMPTS,
        width=job.derivative_width if preview else None,
        height=job.derivative_height if preview else None,
    )
    return result


@dataclass(frozen=True)
class Claim:
    photo_id: uuid.UUID
    token: uuid.UUID


def derivative_directory(settings: Settings) -> Path:
    root = BACKEND_DIRECTORY.parent.resolve()
    path = (root / settings.local_photo_derivatives).resolve()
    if not any(
        path.is_relative_to(root / folder) and path != root / folder
        for folder in (".cache", ".local")
    ):
        raise MediaFailure("storage_unavailable", permanent=True)
    if path == quarantine_directory(settings):
        raise MediaFailure("storage_unavailable", permanent=True)
    return path


async def read_derivative(settings: Settings, job: MediaJob) -> bytes | None:
    """The ready derivative's exact recorded bytes, or None if missing or altered."""
    try:
        path = derivative_directory(settings) / f"{job.derivative_key.hex}.webp"
    except MediaFailure:
        return None

    def read():
        if path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as source:
            content = source.read(MAX_DERIVATIVE_BYTES + 1)
        if (
            len(content) != job.derivative_bytes
            or hashlib.sha256(content).hexdigest() != job.derivative_digest
        ):
            return None
        return content

    return await to_thread.run_sync(read)


def clear_lease(job):
    job.lease_token = job.lease_until = None


async def cancel_photo_job(database, photo_id):
    job = await database.scalar(
        select(MediaJob).where(MediaJob.photo_id == photo_id).with_for_update()
    )
    if job is not None and job.status != "cancelled":
        job.status = "cancelled"
        job.error_code = None
        clear_lease(job)
        job.version += 1
        job.updated_at = datetime.now(UTC)


async def retained_bytes(database, owner_id):
    return await database.scalar(
        select(
            func.coalesce(
                func.sum(PropertyPhoto.byte_size + func.coalesce(MediaJob.derivative_bytes, 0)), 0
            )
        )
        .select_from(PropertyPhoto)
        .outerjoin(MediaJob, MediaJob.photo_id == PropertyPhoto.id)
        .join(Property, Property.id == PropertyPhoto.property_id)
        .where(Property.owner_id == owner_id)
    )


async def claim_job(factory) -> Claim | None:
    now = datetime.now(UTC)
    async with factory() as database, database.begin():
        job = await database.scalar(
            select(MediaJob)
            .where(
                or_(
                    and_(MediaJob.status.in_(("pending", "retry")), MediaJob.available_at <= now),
                    and_(MediaJob.status == "running", MediaJob.lease_until <= now),
                )
            )
            .order_by(MediaJob.available_at, MediaJob.photo_id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        job.version += 1
        job.updated_at = now
        if job.attempts >= MAX_ATTEMPTS:
            job.status, job.error_code = "failed", "attempts_exhausted"
            clear_lease(job)
            return None
        job.status = "running"
        job.attempts += 1
        job.error_code = None
        job.lease_token = uuid.uuid4()
        job.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        return Claim(job.photo_id, job.lease_token)


async def source_bytes(factory, settings, claim):
    async with factory() as database:
        record = (
            await database.execute(
                select(
                    PropertyPhoto.byte_size,
                    PropertyPhoto.content_digest,
                    PropertyPhoto.state,
                    Property.state.label("property_state"),
                    User.status.label("owner_status"),
                )
                .join(Property, Property.id == PropertyPhoto.property_id)
                .join(User, User.id == Property.owner_id)
                .where(PropertyPhoto.id == claim.photo_id)
            )
        ).first()
    if record is None or record.state != "quarantined" or record.property_state != "draft":
        raise MediaFailure("selection_withdrawn", permanent=True)
    if record.owner_status != "active":
        raise MediaFailure("owner_unavailable", blocked=True)
    path = quarantine_directory(settings) / f"{claim.photo_id.hex}.quarantine"

    def read():
        if path.is_symlink() or not path.is_file():
            raise MediaFailure("source_missing", permanent=True)
        with path.open("rb") as source:
            content = source.read(MAX_PHOTO_BYTES + 1)
        if (
            len(content) != record.byte_size
            or hashlib.sha256(content).hexdigest() != record.content_digest
        ):
            raise MediaFailure("source_changed", permanent=True)
        return content

    return await to_thread.run_sync(read)


async def convert_bytes(settings, content, path):
    # A timed process is a resource boundary, not a production OS sandbox.
    # Do not pass DB/provider/OTP/MFA environment secrets to the image decoder.
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG"}
    }
    environment["PYTHONPATH"] = str(BACKEND_DIRECTORY)
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.jobs.image_transform",
        "--output",
        str(path),
        cwd=BACKEND_DIRECTORY.parent,
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        creationflags=0x08000000 if os.name == "nt" else 0,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(content), timeout=45)
    except BaseException:
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    if process.returncode != 0 or len(output) > 512:
        raise MediaFailure("conversion_failed", permanent=True)
    values = json.loads(output)
    width, height = values["width"], values["height"]
    if (
        type(width) is not int
        or type(height) is not int
        or not (1 <= width <= 1600 and 1 <= height <= 1600)
    ):
        raise MediaFailure("conversion_failed", permanent=True)

    def read_bounded():
        if path.is_symlink():
            raise MediaFailure("conversion_failed", permanent=True)
        with path.open("rb") as output:
            return output.read(MAX_DERIVATIVE_BYTES + 1)

    data = await to_thread.run_sync(read_bounded)
    if not 0 < len(data) <= MAX_DERIVATIVE_BYTES:
        raise MediaFailure("derivative_too_large", permanent=True)
    return {
        "derivative_key": uuid.UUID(hex=path.stem),
        "derivative_digest": hashlib.sha256(data).hexdigest(),
        "derivative_bytes": len(data),
        "derivative_width": width,
        "derivative_height": height,
    }


async def finish_job(
    factory, settings, claim, *, derivative=None, scanner_version=None, failure=None
):
    async with factory() as database, database.begin():
        candidate = (
            await database.execute(
                select(PropertyPhoto.property_id, Property.owner_id)
                .join(Property, Property.id == PropertyPhoto.property_id)
                .where(PropertyPhoto.id == claim.photo_id)
            )
        ).first()
        if candidate is None:
            return False
        # Same user -> property -> photo -> job order as owner mutations/closure.
        user = await database.scalar(
            select(User).where(User.id == candidate.owner_id).with_for_update()
        )
        parent = await database.scalar(
            select(Property)
            .where(Property.id == candidate.property_id, Property.owner_id == candidate.owner_id)
            .with_for_update()
        )
        photo = await database.scalar(
            select(PropertyPhoto).where(PropertyPhoto.id == claim.photo_id).with_for_update()
        )
        job = await database.scalar(
            select(MediaJob).where(MediaJob.photo_id == claim.photo_id).with_for_update()
        )
        now = datetime.now(UTC)
        if (
            job is None
            or job.status != "running"
            or job.lease_token != claim.token
            or job.lease_until <= now
        ):
            return False
        if (
            user is None
            or parent is None
            or photo is None
            or parent.state != "draft"
            or photo.state != "quarantined"
            or user.status == "closed"
        ):
            job.status, job.error_code = "cancelled", None
        elif user.status != "active" or "properties:own" not in permissions_for(
            await roles_for(database, user)
        ):
            job.status, job.error_code = "blocked", "owner_unavailable"
        elif failure is not None:
            job.error_code = failure.code
            job.status = (
                "blocked"
                if failure.blocked
                else "rejected"
                if failure.rejected
                else "failed"
                if failure.permanent or job.attempts >= MAX_ATTEMPTS
                else "retry"
            )
            job.available_at = now + timedelta(seconds=min(900, 30 * 2 ** (job.attempts - 1)))
        elif (
            await retained_bytes(database, user.id) + derivative["derivative_bytes"]
            > settings.photo_retained_bytes_limit
        ):
            job.status, job.error_code = "failed", "retention_limit"
        else:
            job.status, job.error_code = "ready", None
            job.scanner_version = scanner_version
            for name, value in derivative.items():
                setattr(job, name, value)
        job.version += 1
        job.updated_at = now
        clear_lease(job)
        return job.status == "ready"


async def run_one(factory, settings):
    claim = await claim_job(factory)
    if claim is None:
        return False
    generated = None
    finalization_attempted = False
    try:
        content = await source_bytes(factory, settings, claim)
        version = await to_thread.run_sync(scan_bytes, settings, content)
        directory = derivative_directory(settings)
        directory.mkdir(parents=True, exist_ok=True)
        generated = directory / f"{claim.token.hex}.webp"
        derivative = await convert_bytes(settings, content, generated)
        finalization_attempted = True
        accepted = await finish_job(
            factory, settings, claim, derivative=derivative, scanner_version=version
        )
        if not accepted:
            await to_thread.run_sync(generated.unlink, True)
    except MediaFailure as error:
        if generated is not None and not finalization_attempted:
            await to_thread.run_sync(generated.unlink, True)
        await finish_job(factory, settings, claim, failure=error)
    except OSError, ValueError, TimeoutError:
        if generated is not None and not finalization_attempted:
            await to_thread.run_sync(generated.unlink, True)
        await finish_job(factory, settings, claim, failure=MediaFailure("processing_unavailable"))
    # On ambiguous commit/disconnection keep the inaccessible derivative; a
    # subsequent audit can reconcile it. Never delete a potentially committed file.
    return True
