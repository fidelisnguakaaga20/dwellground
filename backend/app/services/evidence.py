"""Test-only bounded quarantine; no reader, scanner result or verification outcome."""

import asyncio
import hashlib
import os
import stat
import sys
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select, text

from app.core.config import BACKEND_DIRECTORY
from app.core.database import migration_heads
from app.models.evidence import EvidenceDocument, EvidenceEvent
from app.models.property import Property
from app.schemas.evidence import EvidenceDetail
from app.services import evidence_policy

MAX_BYTES = 10 * 1024 * 1024
MAX_RETAINED = 20
MAX_CURRENT_PER_PURPOSE = 2
MAX_STORAGE_BYTES = 128 * 1024 * 1024
MAX_STORAGE_FILES = 256
STORAGE_LOCK = 19402002


def utc_now():
    return datetime.now(UTC)


def quarantine_directory(settings):
    root = BACKEND_DIRECTORY.parent.resolve()
    path = (root / settings.local_evidence_quarantine).resolve()
    if not any(
        path.is_relative_to(root / name) and path != root / name for name in (".local", ".cache")
    ):
        raise OSError("Evidence storage must remain in a private workspace subdirectory.")
    from app.services.media import derivative_directory
    from app.services.photo import quarantine_directory as photo_directory

    others = (photo_directory(settings), derivative_directory(settings))
    if any(
        path == other or path.is_relative_to(other) or other.is_relative_to(path)
        for other in others
    ):
        raise OSError("Evidence and photo storage must be separate.")
    return path


async def synthetic_runtime(database, settings):
    if not settings.evidence_synthetic_intake:
        return False
    if settings.environment != "test":
        raise HTTPException(503, "Synthetic evidence intake is unavailable.")
    # Settings validates mode/URL. Check the actual connected DB, cluster and schema too.
    from app.models import Base

    actual = await database.scalar(text("SELECT current_database()"))
    directory = await database.scalar(text("SHOW data_directory"))
    expected = BACKEND_DIRECTORY.parent / ".local/postgres/data"
    heads = set((await database.execute(text("SELECT version_num FROM alembic_version"))).scalars())
    tables = set(
        (
            await database.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            )
        ).scalars()
    )
    from pathlib import Path

    actual_path, expected_path = await asyncio.gather(
        asyncio.to_thread(Path(directory).resolve), asyncio.to_thread(expected.resolve)
    )
    current_heads = await asyncio.to_thread(migration_heads)
    if (
        actual != "dwellground_auth_test"
        or actual_path != expected_path
        or heads != current_heads
        or not tables <= {"alembic_version", *Base.metadata.tables}
    ):
        raise HTTPException(503, "Synthetic evidence intake is unavailable.")
    return True


async def binding(database, owner, parent, settings):
    from app.services import review

    current = (await review.load(database, owner, parent, settings.media_scanner)).response
    policy = await evidence_policy.current(database)
    return current.context_digest, policy


def policy_current(policy):
    return (
        policy is not None
        and evidence_policy.effective(evidence_policy.values(policy), utc_now()) == "recorded"
    )


async def require_intake(database, owner, parent, settings):
    if not await synthetic_runtime(database, settings):
        raise HTTPException(
            503, "Document intake is disabled. Approved operating arrangements are still required."
        )
    if (
        parent.state != "draft"
        or owner.email_verified_at is None
        or owner.email.rsplit("@", 1)[-1] not in {"example.com", "example.net", "example.org"}
    ):
        raise HTTPException(
            409, "Synthetic intake requires a verified fictional owner and private draft."
        )
    digest, policy = await binding(database, owner, parent, settings)
    if not policy_current(policy):
        raise HTTPException(409, "Current synthetic evidence policy metadata is required.")
    return digest, policy


async def inspect_document(content):
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG"}
    }
    environment["PYTHONPATH"] = str(BACKEND_DIRECTORY)
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.jobs.document_inspect",
        cwd=BACKEND_DIRECTORY.parent,
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        creationflags=0x08000000 if os.name == "nt" else 0,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(content), timeout=15)
    except BaseException:
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    if process.returncode != 0 or len(output) > 512:
        raise HTTPException(
            422, "Choose a valid bounded image or an unencrypted PDF of 1–20 pages."
        )
    from typing import Literal

    from pydantic import BaseModel, ConfigDict, Field, model_validator

    class Inspection(BaseModel):
        model_config = ConfigDict(extra="forbid", strict=True)
        document_format: Literal["PDF", "JPEG", "PNG", "WEBP"]
        width: int | None = Field(ge=1, le=12000)
        height: int | None = Field(ge=1, le=12000)
        pages: int | None = Field(ge=1, le=20)

        @model_validator(mode="after")
        def bounded(self):
            if self.document_format == "PDF":
                if self.pages is None or self.width is not None or self.height is not None:
                    raise ValueError("Invalid PDF inspection.")
            elif (
                self.pages is not None
                or self.width is None
                or self.height is None
                or self.width * self.height > 24000000
            ):
                raise ValueError("Invalid image inspection.")
            return self

    try:
        metadata = Inspection.model_validate_json(output).model_dump()
    except ValueError:
        raise HTTPException(503, "Document validation is temporarily unavailable.") from None
    return {
        **metadata,
        "byte_size": len(content),
        "content_digest": hashlib.sha256(content).hexdigest(),
    }


def store_original(settings, document_id, content):
    from app.services.evidence_storage import reserve

    reserve(settings, len(content))
    directory = quarantine_directory(settings)
    directory.mkdir(parents=True, exist_ok=True)
    total, count = 0, 0
    for path in directory.iterdir():
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & 0x400
            or len(path.stem) != 32
            or any(ch not in "0123456789abcdef" for ch in path.stem)
            or path.suffix != ".quarantine"
        ):
            raise OSError("Unexpected private evidence storage entry.")
        count += 1
        total += info.st_size
        if count >= MAX_STORAGE_FILES or total + len(content) > MAX_STORAGE_BYTES:
            raise HTTPException(409, "The local evidence storage limit has been reached.")
    if total + len(content) > MAX_STORAGE_BYTES:
        raise HTTPException(409, "The local evidence storage limit has been reached.")
    path = directory / f"{document_id.hex}.quarantine"
    with path.open("xb") as target:
        try:
            target.write(content)
            target.flush()
            os.fsync(target.fileno())
        except BaseException:
            target.close()
            path.unlink(missing_ok=True)
            raise
    return path


async def retained_bytes(database, owner_id):
    original = await database.scalar(
        select(func.coalesce(func.sum(EvidenceDocument.byte_size), 0))
        .join(Property, Property.id == EvidenceDocument.property_id)
        .where(Property.owner_id == owner_id)
    )
    from app.models.evidence_render import EvidenceDerivativePage, EvidenceRenderAttempt

    derivatives = await database.scalar(
        select(func.coalesce(func.sum(EvidenceDerivativePage.byte_size), 0))
        .join(
            EvidenceRenderAttempt,
            EvidenceRenderAttempt.token == EvidenceDerivativePage.generation_token,
        )
        .join(EvidenceDocument, EvidenceDocument.id == EvidenceRenderAttempt.document_id)
        .join(Property, Property.id == EvidenceDocument.property_id)
        .where(Property.owner_id == owner_id)
    )
    from app.models.visit_photo import VisitPhoto

    visits = await database.scalar(
        select(func.coalesce(func.sum(VisitPhoto.byte_size), 0))
        .join(Property, Property.id == VisitPhoto.property_id)
        .where(Property.owner_id == owner_id)
    )
    from app.models.visit_photo_render import VisitPhotoDerivative, VisitPhotoRenderAttempt

    visit_derivatives = await database.scalar(
        select(func.coalesce(func.sum(VisitPhotoDerivative.byte_size), 0))
        .join(
            VisitPhotoRenderAttempt,
            VisitPhotoRenderAttempt.token == VisitPhotoDerivative.generation_token,
        )
        .join(VisitPhoto, VisitPhoto.id == VisitPhotoRenderAttempt.photo_id)
        .join(Property, Property.id == VisitPhoto.property_id)
        .where(Property.owner_id == owner_id)
    )
    return original + derivatives + visits + visit_derivatives


def detail(row, parent, context_digest, policy):
    return EvidenceDetail(
        id=row.id,
        purpose=row.purpose,
        state=row.state,
        version=row.version,
        byte_size=row.byte_size,
        document_format=row.document_format,
        created_at=row.created_at,
        binding_current=parent.state == "draft"
        and row.state == "quarantined"
        and policy_current(policy)
        and policy.version == row.policy_version
        and context_digest == row.context_digest,
    )


async def scan_detail(database, row, parent, context_digest, policy, settings):
    from app.models.evidence_scan import EvidenceScanAttempt, EvidenceScanJob
    from app.services.evidence_scan import current

    result = detail(row, parent, context_digest, policy)
    job = await database.get(EvidenceScanJob, row.id)
    if job is None:
        return result
    receipt = None
    if job.status == "scanned":
        receipt = await database.scalar(
            select(EvidenceScanAttempt).where(
                EvidenceScanAttempt.document_id == row.id,
                EvidenceScanAttempt.number == job.attempts,
                EvidenceScanAttempt.outcome == "scanned",
                EvidenceScanAttempt.scanned_digest == row.content_digest,
            )
        )
    valid = current(row, parent, context_digest, policy)
    result.binding_current = valid
    result.scan_state = (
        "cancelled"
        if row.state != "quarantined"
        else "stale"
        if not valid
        else "stale"
        if job.status == "scanned" and (receipt is None or settings.media_scanner != "clamav")
        else job.status
    )
    from app.services.evidence_render import owner_status

    result.derivative_state, result.derivative_pages = await owner_status(
        database, row, parent, context_digest, policy, settings
    )
    result.binding_current = current(row, parent, context_digest, policy)
    if row.state == "quarantined" and not result.binding_current:
        result.scan_state = "stale"
    return result


def event(database, row, actor, action):
    database.add(
        EvidenceEvent(
            document_id=row.id, actor_user_id=actor.id, version=row.version, action=action
        )
    )


async def withdraw_property_evidence(database, property_id, actor):
    rows = (
        await database.scalars(
            select(EvidenceDocument)
            .where(
                EvidenceDocument.property_id == property_id, EvidenceDocument.state == "quarantined"
            )
            .order_by(EvidenceDocument.id)
            .with_for_update()
        )
    ).all()
    for row in rows:
        row.state = "withdrawn"
        row.version += 1
        row.withdrawn_at = utc_now()
        event(database, row, actor, "withdrawn")
        from app.services.evidence_scan import cancel

        await cancel(database, row.id)


async def history_findings(database):
    rows = list(
        (await database.scalars(select(EvidenceDocument).order_by(EvidenceDocument.id))).all()
    )
    failures = 0
    for row in rows:
        events = list(
            (
                await database.scalars(
                    select(EvidenceEvent)
                    .where(EvidenceEvent.document_id == row.id)
                    .order_by(EvidenceEvent.version)
                )
            ).all()
        )
        expected = ["uploaded"] if row.state == "quarantined" else ["uploaded", row.state]
        if [entry.version for entry in events] != list(range(1, row.version + 1)) or [
            entry.action for entry in events
        ] != expected:
            failures += 1
        parent = await database.get(Property, row.property_id)
        if any(entry.actor_user_id != parent.owner_id for entry in events):
            failures += 1
        from app.models.evidence_policy import EvidencePolicyRevision

        source_policy = await database.get(EvidencePolicyRevision, row.policy_version)
        if source_policy is None:
            failures += 1
        else:
            decision = evidence_policy.values(source_policy)
            if (
                decision.state != "recorded"
                or not decision.valid_from <= row.created_at < decision.valid_until
            ):
                failures += 1
        if parent.state != "draft" and row.state == "quarantined":
            failures += 1
    return failures
