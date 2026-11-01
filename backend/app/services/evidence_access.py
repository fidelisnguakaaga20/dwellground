"""Synthetic-only, session-bound derivative viewing; never original evidence."""

import hashlib
import json
import re
import stat
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.models.assignment import VerificationAssignment, VerificationAssignmentEvent
from app.models.evidence import EvidenceDocument
from app.models.evidence_access import EvidenceAccessEvent, EvidenceAccessGrant
from app.models.evidence_policy import EvidencePolicyRevision
from app.models.evidence_render import (
    EvidenceDerivativePage,
    EvidenceRenderAttempt,
    EvidenceRenderJob,
)
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.models.review import ReviewEvent
from app.services import (
    assignment,
    evidence,
    evidence_policy,
    evidence_render,
    evidence_scan,
)
from app.services.evidence_raster import check_webp
from app.services.evidence_storage import derivative_directory as document_directory
from app.services.media import derivative_directory as photo_directory
from app.services.mfa import require_permission

CATEGORIES = {"photo_review", "identity", "letting_authority"}
MAX_READS = 20


def now():
    return datetime.now(UTC)


def digest(values):
    return hashlib.sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def permission(category):
    if category not in CATEGORIES:
        raise HTTPException(404, "Review category not found.")
    return "photo_review:read" if category == "photo_review" else "evidence:read"


async def runtime(database, settings):
    if not settings.evidence_synthetic_access or not await evidence.synthetic_runtime(
        database, settings
    ):
        raise HTTPException(
            503, "Staff file viewing is disabled pending approved operating arrangements."
        )
    if settings.media_scanner != "clamav":
        raise HTTPException(503, "Scanned synthetic derivatives are required.")


async def context(database, actor, property_id, category, settings):
    require_permission(actor, permission(category))
    return await review_context(database, actor, property_id, category, settings)


async def review_context(database, actor, property_id, category, settings):
    """Shared duty/policy context; callers establish their separate capability first."""
    await runtime(database, settings)
    administrator = actor.roles == ["administrator"]
    locked_assignee = None
    if administrator:
        selected = await database.get(VerificationAssignment, property_id)
        if selected is None or selected.assigned_by_user_id != actor.user.id:
            raise HTTPException(404, "Review duty not found.")
        # Verifier identity precedes owner/property locks, including administrator reads.
        locked_assignee = selected.assignee_user_id
        await assignment.lock_verifier(database, actor.user, locked_assignee)
    current, duty = await assignment.load(
        database, actor.user, property_id, settings.media_scanner, administrator
    )
    if (
        duty is None
        or current.effective_state != "accepted"
        or (
            administrator
            and (
                duty.assigned_by_user_id != actor.user.id
                or duty.assignee_user_id != locked_assignee
            )
        )
    ):
        raise HTTPException(409, "A current accepted review duty is required.")
    from app.models.auth import User
    from app.models.property import Property

    parent = await database.get(Property, property_id)
    owner = await database.get(User, parent.owner_id)
    if owner.email_verified_at is None or owner.email.rsplit("@", 1)[-1] not in {
        "example.com",
        "example.net",
        "example.org",
    }:
        raise HTTPException(409, "Only fictional verified owners may be used in this harness.")
    policy = await evidence_policy.current(database)
    if not evidence.policy_current(policy):
        raise HTTPException(409, "Current synthetic evidence policy is required.")
    rule = next((r for r in evidence_policy.values(policy).rules if r.category == category), None)
    if rule is None or actor.roles[0] not in rule.reviewer_roles:
        raise HTTPException(403, "This category is not authorized for this reviewer.")
    deadline = min(
        current.availability_expires_at,
        duty.due_at,
        evidence_policy.values(policy).valid_until,
        actor.record.expires_at,
        actor.record.created_at + timedelta(hours=12),
        actor.record.last_seen_at + timedelta(minutes=15),
        actor.record.last_seen_at + timedelta(seconds=actor.record.idle_timeout_seconds),
    )
    return owner, parent, current, duty, policy, rule, deadline


def check_time(settings, deadline):
    if (
        not settings.evidence_synthetic_access
        or not settings.evidence_synthetic_intake
        or settings.media_scanner != "clamav"
        or now() >= deadline
    ):
        raise HTTPException(409, "This temporary review context expired or became unavailable.")


async def resource(database, ctx, category, resource_id, settings):
    owner, parent, current, duty, policy, rule, deadline = ctx
    if category == "photo_review":
        photo = await database.get(PropertyPhoto, resource_id)
        job = await database.get(MediaJob, resource_id)
        if (
            photo is None
            or photo.property_id != parent.id
            or photo.state != "quarantined"
            or job is None
            or job.status != "ready"
        ):
            raise HTTPException(404, "Prepared review image not found.")
        deadline = min(deadline, photo.created_at + timedelta(days=rule.raw_retention_days))
        if (
            not job.scanner_version
            or not re.fullmatch(evidence_scan.VERSION_PATTERN, job.scanner_version)
            or not photo.created_at <= job.updated_at < deadline
        ):
            raise HTTPException(409, "This photo receipt is not current.")
        key, size, sha, width, height = (
            job.derivative_key,
            job.derivative_bytes,
            job.derivative_digest,
            job.derivative_width,
            job.derivative_height,
        )
        binding = [
            photo.id,
            photo.version,
            photo.content_digest,
            job.version,
            job.scanner_version,
            job.updated_at,
        ]
        directory = photo_directory(settings)
        ordinal = 1
    else:
        page = await database.get(EvidenceDerivativePage, resource_id)
        generation = (
            await database.get(EvidenceRenderAttempt, page.generation_token) if page else None
        )
        document = (
            await database.get(EvidenceDocument, generation.document_id) if generation else None
        )
        if document is None or document.property_id != parent.id or document.purpose != category:
            raise HTTPException(404, "Prepared review image not found.")
        status, _ = await evidence_render.owner_status(
            database, document, parent, current.context_digest, policy, settings
        )
        job = await database.get(EvidenceRenderJob, document.id)
        if (
            status != "ready"
            or job.ready_token != generation.token
            or generation.renderer not in {"pypdfium2/5.14.0", "Pillow/13.0.0"}
        ):
            raise HTTPException(409, "This document generation is not current.")
        receipt = await database.get(evidence_render.EvidenceScanAttempt, job.source_scan_token)
        deadline = min(deadline, evidence_scan.deadline(document, policy))
        if not receipt.finished_at <= generation.started_at <= generation.finished_at < deadline:
            raise HTTPException(409, "This document receipt is not current.")
        key, size, sha, width, height = (
            page.id,
            page.byte_size,
            page.content_digest,
            page.width,
            page.height,
        )
        binding = [
            document.id,
            document.version,
            document.content_digest,
            job.version,
            job.source_scan_token,
            receipt.scanner_version,
            generation.token,
            generation.renderer,
            generation.finished_at,
        ]
        directory, ordinal = document_directory(settings), page.ordinal
    check_time(settings, deadline)
    snapshot = [
        parent.id,
        current.review_version,
        current.context_digest,
        duty.version,
        duty.assignee_user_id,
        duty.assigned_by_user_id,
        duty.due_at,
        policy.version,
        policy.digest,
        category,
        resource_id,
        binding,
        key,
        size,
        sha,
        width,
        height,
    ]
    return {
        "id": resource_id,
        "ordinal": ordinal,
        "path": directory / f"{key.hex}.webp",
        "size": size,
        "sha": sha,
        "width": width,
        "height": height,
        "binding": digest(snapshot),
        "deadline": deadline,
    }


async def choices(database, ctx, category, settings):
    parent = ctx[1]
    if category == "photo_review":
        ids = (
            await database.scalars(
                select(PropertyPhoto.id)
                .where(PropertyPhoto.property_id == parent.id, PropertyPhoto.state == "quarantined")
                .order_by(PropertyPhoto.id)
            )
        ).all()
    else:
        ids = (
            await database.scalars(
                select(EvidenceDerivativePage.id)
                .join(
                    EvidenceRenderAttempt,
                    EvidenceRenderAttempt.token == EvidenceDerivativePage.generation_token,
                )
                .join(EvidenceDocument, EvidenceDocument.id == EvidenceRenderAttempt.document_id)
                .join(
                    EvidenceRenderJob, EvidenceRenderJob.ready_token == EvidenceRenderAttempt.token
                )
                .where(
                    EvidenceDocument.property_id == parent.id,
                    EvidenceDocument.purpose == category,
                    EvidenceDocument.state == "quarantined",
                    EvidenceRenderJob.status == "ready",
                )
                .order_by(EvidenceDerivativePage.generation_token, EvidenceDerivativePage.ordinal)
                .limit(40)
            )
        ).all()
    result = []
    for value in ids:
        try:
            item = await resource(database, ctx, category, value, settings)
        except HTTPException as error:
            if error.status_code not in {404, 409}:
                raise
            continue
        result.append(({"id": value, "page": item["ordinal"]}, item["deadline"]))
    check_time(settings, ctx[-1])
    return [choice for choice, deadline in result if now() < deadline]


def immutable(grant):
    return [
        grant.id,
        grant.actor_id,
        grant.session_id,
        grant.property_id,
        grant.category,
        grant.photo_id,
        grant.page_id,
        grant.review_version,
        grant.assignment_version,
        grant.policy_version,
        grant.binding_digest,
        grant.created_at,
        grant.expires_at,
    ]


async def history(database, grant):
    events = list(
        (
            await database.scalars(
                select(EvidenceAccessEvent)
                .where(EvidenceAccessEvent.grant_id == grant.id)
                .order_by(EvidenceAccessEvent.sequence)
                .limit(1001)
            )
        ).all()
    )
    valid = (
        grant.grant_digest == digest(immutable(grant))
        and 1 <= len(events) <= 1000
        and await source_history_valid(database, grant)
    )
    previous, timestamp = grant.grant_digest, grant.created_at
    reads, revoked = 0, None
    for index, event in enumerate(events, 1):
        valid = (
            valid
            and event.sequence == index
            and event.created_at >= timestamp
            and event.digest == digest([previous, index, event.action, event.created_at])
        )
        valid = valid and (event.action == "issued" if index == 1 else event.action != "issued")
        valid = valid and (revoked is None)
        if event.action == "read":
            reads += 1
            valid = valid and event.created_at < grant.expires_at
        if event.action == "revoked":
            revoked = event.created_at
        previous, timestamp = event.digest, event.created_at
    if not valid or reads > MAX_READS or revoked != grant.revoked_at:
        raise HTTPException(503, "Temporary access history is unavailable.")
    return events


async def source_history_valid(database, grant):
    submitted = await database.scalar(
        select(ReviewEvent).where(
            ReviewEvent.property_id == grant.property_id,
            ReviewEvent.version == grant.review_version,
        )
    )
    accepted = await database.scalar(
        select(VerificationAssignmentEvent).where(
            VerificationAssignmentEvent.property_id == grant.property_id,
            VerificationAssignmentEvent.version == grant.assignment_version,
        )
    )
    assigned = await database.scalar(
        select(VerificationAssignmentEvent).where(
            VerificationAssignmentEvent.property_id == grant.property_id,
            VerificationAssignmentEvent.version == grant.assignment_version - 1,
        )
    )
    policy = await database.get(EvidencePolicyRevision, grant.policy_version)
    if not (submitted and accepted and assigned and policy):
        return False
    values = evidence_policy.values(policy)
    rule = next((r for r in values.rules if r.category == grant.category), None)
    reviewer = (
        "property_verifier" if grant.actor_id == accepted.assignee_user_id else "administrator"
    )
    if not (
        submitted.action == "submitted"
        and accepted.action == "accepted"
        and assigned.action == "assigned"
        and accepted.review_version == assigned.review_version == submitted.version
        and accepted.context_digest == assigned.context_digest == submitted.context_digest
        and accepted.assignee_user_id == assigned.assignee_user_id
        and grant.actor_id in {accepted.assignee_user_id, assigned.actor_user_id}
        and accepted.created_at <= grant.created_at
        and accepted.due_at is not None
        and grant.expires_at <= accepted.due_at
        and values.state == "recorded"
        and rule is not None
        and reviewer in rule.reviewer_roles
        and values.valid_from <= grant.created_at < grant.expires_at <= values.valid_until
        and grant.expires_at <= grant.created_at + timedelta(seconds=rule.access_seconds)
    ):
        return False
    if grant.category == "photo_review":
        photo = await database.get(PropertyPhoto, grant.photo_id)
        return photo is not None and photo.property_id == grant.property_id
    page = await database.get(EvidenceDerivativePage, grant.page_id)
    generation = await database.get(EvidenceRenderAttempt, page.generation_token) if page else None
    document = await database.get(EvidenceDocument, generation.document_id) if generation else None
    return (
        document is not None
        and document.property_id == grant.property_id
        and document.purpose == grant.category
    )


async def record(database, grant, action, events=None):
    events = events if events is not None else await history(database, grant)
    if len(events) >= (1000 if action == "revoked" else 999):
        raise HTTPException(409, "This temporary grant is exhausted.")
    timestamp = now()
    sequence = len(events) + 1
    previous = events[-1].digest if events else grant.grant_digest
    database.add(
        EvidenceAccessEvent(
            grant_id=grant.id,
            sequence=sequence,
            action=action,
            created_at=timestamp,
            digest=digest([previous, sequence, action, timestamp]),
        )
    )
    if action == "revoked":
        grant.revoked_at = timestamp
    await database.flush()


async def issue(database, actor, ctx, category, resource_id, expected, settings):
    current, duty, policy, rule = ctx[2:6]
    if expected != current.context_digest:
        raise HTTPException(409, "This review changed. Reload the prepared images.")
    item = await resource(database, ctx, category, resource_id, settings)
    timestamp = now()
    grant = EvidenceAccessGrant(
        id=uuid.uuid4(),
        actor_id=actor.user.id,
        session_id=actor.record.id,
        property_id=ctx[1].id,
        category=category,
        photo_id=resource_id if category == "photo_review" else None,
        page_id=resource_id if category != "photo_review" else None,
        review_version=current.review_version,
        assignment_version=duty.version,
        policy_version=policy.version,
        binding_digest=item["binding"],
        created_at=timestamp,
        expires_at=min(timestamp + timedelta(seconds=rule.access_seconds), item["deadline"]),
    )
    grant.grant_digest = digest(immutable(grant))
    database.add(grant)
    await database.flush()
    await record(database, grant, "issued", [])
    check_time(settings, grant.expires_at)
    return grant


async def own_grant(database, actor, grant_id):
    grant = await database.scalar(
        select(EvidenceAccessGrant)
        .where(
            EvidenceAccessGrant.id == grant_id,
            EvidenceAccessGrant.actor_id == actor.user.id,
            EvidenceAccessGrant.session_id == actor.record.id,
        )
        .with_for_update()
    )
    if grant is None:
        raise HTTPException(404, "Temporary access not found.")
    require_permission(actor, permission(grant.category))
    return grant


def read_image(item):
    path = item["path"]
    before = path.lstat()
    if (
        not stat.S_ISREG(before.st_mode)
        or getattr(before, "st_file_attributes", 0) & 0x400
        or before.st_size != item["size"]
        or not 1 <= item["size"] <= 2 * 1024 * 1024
    ):
        raise OSError("Private image unavailable.")
    with path.open("rb") as source:
        import os

        opened = os.fstat(source.fileno())
        data = source.read(2 * 1024 * 1024 + 1)
    after = path.lstat()
    if (
        (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        != (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
        or (before.st_ino, before.st_mtime_ns) != (after.st_ino, after.st_mtime_ns)
        or len(data) != item["size"]
        or hashlib.sha256(data).hexdigest() != item["sha"]
    ):
        raise OSError("Private image unavailable.")
    check_webp(data, item["width"], item["height"])
    return data


async def read(database, actor, grant, settings):
    from anyio import to_thread

    events = await history(database, grant)
    if grant.revoked_at is not None or sum(e.action == "read" for e in events) >= MAX_READS:
        raise HTTPException(409, "This temporary access is closed or exhausted.")
    check_time(settings, grant.expires_at)
    ctx = await context(database, actor, grant.property_id, grant.category, settings)
    item = await resource(database, ctx, grant.category, grant.photo_id or grant.page_id, settings)
    if (
        grant.binding_digest != item["binding"]
        or grant.review_version != ctx[2].review_version
        or grant.assignment_version != ctx[3].version
        or grant.policy_version != ctx[4].version
    ):
        raise HTTPException(409, "This temporary access no longer matches the current review.")
    try:
        data = await to_thread.run_sync(read_image, item)
    except OSError, ValueError:
        raise HTTPException(503, "The private image is temporarily unavailable.") from None
    check_time(settings, min(grant.expires_at, item["deadline"]))
    await record(database, grant, "read", events)
    check_time(settings, min(grant.expires_at, item["deadline"]))
    return data, min(grant.expires_at, item["deadline"])


async def history_findings(database):
    for grant in (await database.scalars(select(EvidenceAccessGrant))).all():
        try:
            await history(database, grant)
        except HTTPException:
            return 1
    return 0
