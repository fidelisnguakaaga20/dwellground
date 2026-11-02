"""Dedicated synthetic visit-photo grants; never original bytes or findings."""

import uuid
from datetime import UTC, datetime, timedelta

from anyio import to_thread
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.assignment import VerificationAssignmentEvent
from app.models.evidence_policy import EvidencePolicyRevision
from app.models.review import ReviewEvent
from app.models.visit_photo import VisitPhoto
from app.models.visit_photo_access import VisitPhotoAccessEvent, VisitPhotoAccessGrant
from app.models.visit_photo_render import (
    VisitPhotoDerivative,
    VisitPhotoRenderAttempt,
    VisitPhotoRenderJob,
)
from app.models.visit_photo_scan import VisitPhotoScanAttempt, VisitPhotoScanJob
from app.services import evidence_access as base
from app.services import evidence_policy, visit_photo
from app.services import visit_photo_render as render
from app.services import visit_photo_scan as scan
from app.services.evidence_storage import derivative_directory
from app.services.mfa import require_permission

MAX_GRANTS = 128
MAX_READS = 20
IMMUTABLE = (
    "id",
    "actor_id",
    "session_id",
    "property_id",
    "photo_id",
    "page_id",
    "review_version",
    "assignment_version",
    "visit_version",
    "consent_version",
    "policy_version",
    "binding_digest",
    "created_at",
    "expires_at",
    "authorized_until",
)


def now():
    return datetime.now(UTC)


def check_time(settings, deadline):
    base.check_time(settings, deadline)
    if (
        not settings.visit_photo_synthetic_access
        or not settings.visit_photos_synthetic
        or not settings.field_visits_synthetic
        or now() >= deadline
    ):
        raise HTTPException(409, "Temporary visit-photo access expired or became unavailable.")


async def context(db, actor, property_id, settings):
    require_permission(actor, "visit_photos:read")
    if not settings.visit_photo_synthetic_access or not await scan.runtime(db, settings):
        raise HTTPException(
            503, "Visit-photo viewing is disabled pending approved operating arrangements."
        )
    return await base.review_context(db, actor, property_id, "visit_evidence", settings)


async def provenance(db, page_id):
    page = await db.get(VisitPhotoDerivative, page_id)
    generation = await db.get(VisitPhotoRenderAttempt, page.generation_token) if page else None
    photo = await db.get(VisitPhoto, generation.photo_id) if generation else None
    if photo is None:
        raise HTTPException(404, "Prepared visit photograph not found.")
    _, consent = await visit_photo.photo_history(db, photo)
    visit, policy, _ = await visit_photo.source(db, consent)
    job = await db.get(VisitPhotoRenderJob, photo.id)
    await render.validate_history(db, photo, job)
    receipt = await db.get(VisitPhotoScanAttempt, generation.source_scan_token)
    if generation.outcome != "ready" or receipt is None or receipt.outcome != "scanned":
        raise HTTPException(503, "Visit-photo access source is unavailable.")
    return page, generation, photo, consent, visit, policy, receipt


def binding(
    property_id,
    review_version,
    context_digest,
    assignment_version,
    verifier,
    administrator,
    due_at,
    source,
):
    page, generation, photo, consent, visit, policy, receipt = source
    return base.digest(
        [
            property_id,
            review_version,
            context_digest,
            assignment_version,
            verifier,
            administrator,
            due_at,
            policy.version,
            policy.digest,
            visit.version,
            visit.digest,
            consent.version,
            consent.digest,
            photo.id,
            generation.photo_version,
            photo.content_digest,
            photo.source_digest,
            receipt.token,
            receipt.receipt_digest,
            generation.token,
            generation.receipt_digest,
            page.id,
            page.byte_size,
            page.content_digest,
            page.width,
            page.height,
        ]
    )


async def resource(db, ctx, page_id, settings):
    # Candidate lookup is reference-only; acquire the established verifier/owner/
    # context/scan/render locks before validating or reading any bytes.
    page = await db.get(VisitPhotoDerivative, page_id)
    generation = await db.get(VisitPhotoRenderAttempt, page.generation_token) if page else None
    photo = await db.get(VisitPhoto, generation.photo_id) if generation else None
    if photo is None or photo.property_id != ctx[1].id:
        raise HTTPException(404, "Prepared visit photograph not found.")
    source_context = await scan.source_context(db, settings, photo.id)
    if source_context is None or not source_context[1]:
        raise HTTPException(409, "The appointment or photo permission is no longer current.")
    scanned = await db.get(
        VisitPhotoScanJob, photo.id, with_for_update=True, populate_existing=True
    )
    job = await db.get(VisitPhotoRenderJob, photo.id, with_for_update=True, populate_existing=True)
    source = await provenance(db, page_id)
    page, generation, photo, consent, visit, policy, _ = source
    if (
        job.status != "ready"
        or job.ready_token != generation.token
        or scanned.status != "scanned"
        or photo.state != "quarantined"
        or policy.version != ctx[4].version
        or visit.assignment_version != ctx[3].version
        or visit.review_version != ctx[2].review_version
    ):
        raise HTTPException(409, "This prepared visit photograph is no longer current.")
    deadline = min(ctx[-1], source_context[2])
    check_time(settings, deadline)
    return {
        "id": page.id,
        "photo_id": photo.id,
        "visit_version": visit.version,
        "consent_version": consent.version,
        "ordinal": 1,
        "path": derivative_directory(settings) / f"{page.id.hex}.webp",
        "size": page.byte_size,
        "sha": page.content_digest,
        "width": page.width,
        "height": page.height,
        "binding": binding(
            ctx[1].id,
            ctx[2].review_version,
            ctx[2].context_digest,
            ctx[3].version,
            ctx[3].assignee_user_id,
            ctx[3].assigned_by_user_id,
            ctx[3].due_at,
            source,
        ),
        "deadline": deadline,
    }


async def current_items(db, ctx, settings):
    """Resolve every current prepared photograph, taking source locks in established order."""
    ids = list(
        (
            await db.scalars(
                select(VisitPhotoDerivative.id)
                .join(
                    VisitPhotoRenderAttempt,
                    VisitPhotoRenderAttempt.token == VisitPhotoDerivative.generation_token,
                )
                .join(VisitPhoto, VisitPhoto.id == VisitPhotoRenderAttempt.photo_id)
                .join(
                    VisitPhotoRenderJob,
                    VisitPhotoRenderJob.ready_token == VisitPhotoRenderAttempt.token,
                )
                .where(
                    VisitPhoto.property_id == ctx[1].id,
                    VisitPhoto.state == "quarantined",
                    VisitPhotoRenderJob.status == "ready",
                )
                .order_by(VisitPhotoDerivative.id)
                .limit(visit_photo.MAX_RETAINED + 1)
            )
        ).all()
    )
    if len(ids) > visit_photo.MAX_RETAINED:
        raise HTTPException(503, "Visit-photo history exceeds its bound.")
    result = {}
    for page_id in ids:
        try:
            result[page_id] = await resource(db, ctx, page_id, settings)
        except HTTPException as failure:
            if failure.status_code not in {404, 409}:
                raise
    check_time(settings, ctx[-1])
    return {key: item for key, item in result.items() if now() < item["deadline"]}


async def choices(db, ctx, settings):
    return [{"id": key, "page": 1} for key in await current_items(db, ctx, settings)]


async def source_history_valid(db, grant):
    submitted = await db.scalar(
        select(ReviewEvent).where(
            ReviewEvent.property_id == grant.property_id,
            ReviewEvent.version == grant.review_version,
        )
    )
    accepted = await db.scalar(
        select(VerificationAssignmentEvent).where(
            VerificationAssignmentEvent.property_id == grant.property_id,
            VerificationAssignmentEvent.version == grant.assignment_version,
        )
    )
    assigned = await db.scalar(
        select(VerificationAssignmentEvent).where(
            VerificationAssignmentEvent.property_id == grant.property_id,
            VerificationAssignmentEvent.version == grant.assignment_version - 1,
        )
    )
    policy = await db.get(EvidencePolicyRevision, grant.policy_version)
    if not (submitted and accepted and assigned and policy):
        return False
    source = await provenance(db, grant.page_id)
    _, generation, photo, consent, visit, source_policy, _ = source
    values = evidence_policy.values(policy)
    rule = next((r for r in values.rules if r.category == "visit_evidence"), None)
    reviewer = (
        "property_verifier" if grant.actor_id == accepted.assignee_user_id else "administrator"
    )
    return bool(
        submitted.action == "submitted"
        and accepted.action == "accepted"
        and assigned.action == "assigned"
        and accepted.review_version == assigned.review_version == submitted.version
        and accepted.context_digest == assigned.context_digest == submitted.context_digest
        and accepted.assignee_user_id
        == assigned.assignee_user_id
        == visit.verifier_id
        == consent.verifier_id
        and grant.actor_id in {accepted.assignee_user_id, assigned.actor_user_id}
        and accepted.created_at <= grant.created_at
        and accepted.due_at
        and grant.expires_at <= accepted.due_at
        and photo.id == grant.photo_id
        and photo.property_id == grant.property_id
        and consent.version == grant.consent_version
        and visit.version == grant.visit_version
        and visit.assignment_version == grant.assignment_version
        and source_policy.version == grant.policy_version
        and policy.digest == source_policy.digest
        and values.state == "recorded"
        and rule
        and reviewer in rule.reviewer_roles
        and values.valid_from <= grant.created_at < grant.expires_at <= values.valid_until
        and generation.finished_at <= grant.created_at
        and grant.expires_at <= photo.created_at + timedelta(days=rule.raw_retention_days)
        and grant.expires_at <= grant.created_at + timedelta(seconds=rule.access_seconds)
        and grant.binding_digest
        == binding(
            grant.property_id,
            submitted.version,
            submitted.context_digest,
            accepted.version,
            accepted.assignee_user_id,
            assigned.actor_user_id,
            accepted.due_at,
            source,
        )
    )


async def history(db, grant):
    events = list(
        (
            await db.scalars(
                select(VisitPhotoAccessEvent)
                .where(VisitPhotoAccessEvent.grant_id == grant.id)
                .order_by(VisitPhotoAccessEvent.sequence)
                .limit(1001)
            )
        ).all()
    )
    valid = (
        grant.grant_digest == base.digest([getattr(grant, key) for key in IMMUTABLE])
        and 1 <= len(events) <= 1000
        and await source_history_valid(db, grant)
    )
    previous, timestamp, reads, revoked = grant.grant_digest, grant.created_at, 0, None
    for index, event in enumerate(events, 1):
        valid = bool(
            valid
            and event.sequence == index
            and event.created_at >= timestamp
            and event.digest == base.digest([previous, index, event.action, event.created_at])
            and (event.action == "issued" if index == 1 else event.action != "issued")
            and revoked is None
        )
        if event.action == "read":
            reads += 1
            valid = valid and event.created_at < grant.expires_at
        if event.action == "revoked":
            revoked = event.created_at
        previous, timestamp = event.digest, event.created_at
    if not valid or reads > MAX_READS or revoked != grant.revoked_at:
        raise HTTPException(503, "Temporary visit-photo access history is unavailable.")
    return events


async def record(db, grant, action, events=None):
    events = events if events is not None else await history(db, grant)
    if len(events) >= (1000 if action == "revoked" else 999):
        raise HTTPException(409, "This temporary visit-photo grant is exhausted.")
    timestamp, sequence = now(), len(events) + 1
    previous = events[-1].digest if events else grant.grant_digest
    db.add(
        VisitPhotoAccessEvent(
            grant_id=grant.id,
            sequence=sequence,
            action=action,
            created_at=timestamp,
            digest=base.digest([previous, sequence, action, timestamp]),
        )
    )
    if action == "revoked":
        grant.revoked_at = timestamp
    await db.flush()


async def issue(db, actor, ctx, page_id, expected, settings):
    if expected != ctx[2].context_digest:
        raise HTTPException(409, "This review changed. Reload the visit photographs.")
    item = await resource(db, ctx, page_id, settings)
    count = await db.scalar(
        select(func.count())
        .select_from(VisitPhotoAccessGrant)
        .where(VisitPhotoAccessGrant.photo_id == item["photo_id"])
    )
    if count >= MAX_GRANTS:
        raise HTTPException(409, "The retained visit-photo grant limit has been reached.")
    timestamp = now()
    grant = VisitPhotoAccessGrant(
        id=uuid.uuid4(),
        actor_id=actor.user.id,
        session_id=actor.record.id,
        property_id=ctx[1].id,
        photo_id=item["photo_id"],
        page_id=page_id,
        review_version=ctx[2].review_version,
        assignment_version=ctx[3].version,
        visit_version=item["visit_version"],
        consent_version=item["consent_version"],
        policy_version=ctx[4].version,
        binding_digest=item["binding"],
        created_at=timestamp,
        expires_at=min(timestamp + timedelta(seconds=ctx[5].access_seconds), item["deadline"]),
        authorized_until=item["deadline"],
    )
    grant.grant_digest = base.digest([getattr(grant, key) for key in IMMUTABLE])
    db.add(grant)
    await db.flush()
    await record(db, grant, "issued", [])
    check_time(settings, grant.expires_at)
    return grant


async def own_grant(db, actor, grant_id, *, lock=True):
    require_permission(actor, "visit_photos:read")
    query = select(VisitPhotoAccessGrant).where(
        VisitPhotoAccessGrant.id == grant_id,
        VisitPhotoAccessGrant.actor_id == actor.user.id,
        VisitPhotoAccessGrant.session_id == actor.record.id,
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    grant = await db.scalar(query)
    if grant is None:
        raise HTTPException(404, "Temporary visit-photo access not found.")
    return grant


async def read(db, actor, ctx, grant, settings):
    events = await history(db, grant)
    if grant.revoked_at is not None or sum(e.action == "read" for e in events) >= MAX_READS:
        raise HTTPException(409, "This temporary visit-photo access is closed or exhausted.")
    item = await resource(db, ctx, grant.page_id, settings)
    if grant.binding_digest != item["binding"]:
        raise HTTPException(409, "This temporary access no longer matches the visit photograph.")
    deadline = min(grant.expires_at, grant.authorized_until, item["deadline"])
    check_time(settings, deadline)
    try:
        data = await to_thread.run_sync(base.read_image, item)
    except OSError, ValueError:
        raise HTTPException(
            503, "The private visit photograph is temporarily unavailable."
        ) from None
    check_time(settings, deadline)
    await record(db, grant, "read", events)
    check_time(settings, deadline)
    return data, deadline


async def cancel_photo(db, photo):
    grants = list(
        (
            await db.scalars(
                select(VisitPhotoAccessGrant)
                .where(
                    VisitPhotoAccessGrant.photo_id == photo.id,
                    VisitPhotoAccessGrant.revoked_at.is_(None),
                    VisitPhotoAccessGrant.expires_at > now(),
                )
                .order_by(VisitPhotoAccessGrant.id)
                .with_for_update()
                .limit(MAX_GRANTS + 1)
            )
        ).all()
    )
    if len(grants) > MAX_GRANTS:
        raise HTTPException(503, "Visit-photo access history exceeds its bound.")
    for grant in grants:
        await record(db, grant, "revoked")


async def history_findings(db):
    failures = 0
    for grant in (await db.scalars(select(VisitPhotoAccessGrant))).all():
        try:
            await history(db, grant)
        except HTTPException:
            failures += 1
    return failures
