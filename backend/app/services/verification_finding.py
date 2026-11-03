"""Exact-source findings and independent review results; no publication or new file access."""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.models.assignment import VerificationAssignmentEvent
from app.models.evidence_access import EvidenceAccessGrant
from app.models.evidence_policy import EvidencePolicyRevision
from app.models.property import Property
from app.models.review import ReviewEvent
from app.models.verification_finding import VerificationFinding, VerificationFindingEvent
from app.models.visit_photo_access import VisitPhotoAccessGrant
from app.schemas.verification_finding import (
    FindingChecklist,
    FindingDetail,
    FindingReview,
    FindingReviewItem,
)
from app.services import evidence_access as access
from app.services import evidence_policy, field_visit
from app.services import visit_photo_access as visit_access

CATEGORIES = ("identity", "letting_authority", "photo_location", "property_visit")
ACTIVE = {"draft", "submitted"}
SETTLED = ACTIVE | {"accepted"}
DECIDED = {"accepted", "returned"}
RETURN_REASONS = ("source_unclear", "wrong_source", "outcome_unsupported", "new_visit_needed")
# Joined the hash chain later; omitted when absent so earlier chains stay valid.
OPTIONAL = ("visit_grant_id", "review_grant_id", "review_visit_grant_id", "return_reason")
SNAPSHOT = (
    "review_version",
    "assignment_version",
    "context_digest",
    "policy_version",
    "policy_digest",
    "owner_id",
    "verifier_id",
    "grant_id",
    "visit_grant_id",
    "binding_digest",
    "attested",
    "outcome",
    "reason",
    "observed_at",
    "expires_at",
)
HASH_FIELDS = (
    "property_id",
    "category",
    "version",
    *SNAPSHOT,
    "review_grant_id",
    "review_visit_grant_id",
    "return_reason",
    "actor_id",
    "action",
    "created_at",
    "previous_digest",
)


def now():
    return datetime.now(UTC)


def source_category(category):
    return "photo_review" if category in {"photo_location", "property_visit"} else category


def days(category):
    return 180 if category in {"identity", "letting_authority"} else 90


def digest(event):
    values = {
        name: getattr(event, name)
        for name in HASH_FIELDS
        if name not in OPTIONAL or getattr(event, name) is not None
    }
    for name, value in values.items():
        if isinstance(value, datetime):
            values[name] = value.astimezone(UTC).isoformat()
    return access.digest(values)


async def history(database, head):
    events = list(
        (
            await database.scalars(
                select(VerificationFindingEvent)
                .where(
                    VerificationFindingEvent.property_id == head.property_id,
                    VerificationFindingEvent.category == head.category,
                )
                .order_by(VerificationFindingEvent.version)
                .limit(257)
            )
        ).all()
    )
    if not events or len(events) != head.version or len(events) > 256:
        raise HTTPException(503, "Finding history is unavailable.")
    parent = await database.get(Property, head.property_id)
    previous = None
    for number, event in enumerate(events, 1):
        accepted = await database.scalar(
            select(VerificationAssignmentEvent).where(
                VerificationAssignmentEvent.property_id == head.property_id,
                VerificationAssignmentEvent.version == event.assignment_version,
            )
        )
        submitted = await database.scalar(
            select(ReviewEvent).where(
                ReviewEvent.property_id == head.property_id,
                ReviewEvent.version == event.review_version,
            )
        )
        policy = await database.get(EvidencePolicyRevision, event.policy_version)
        values = evidence_policy.values(policy) if policy else None
        rule = (
            next(
                (
                    r
                    for r in values.rules
                    if r.category
                    == (
                        "visit_evidence"
                        if head.category == "property_visit"
                        else source_category(head.category)
                    )
                ),
                None,
            )
            if values
            else None
        )
        paired = (
            event.outcome == "not_established"
            and event.grant_id is None
            and event.visit_grant_id is None
            and event.binding_digest is None
            and not event.attested
            and event.reason in {"evidence_missing", "unable_to_review", "visit_pending"}
        ) or (
            event.outcome in {"supports_review", "inconsistent"}
            and (event.grant_id is None) != (event.visit_grant_id is None)
            and event.binding_digest is not None
            and event.attested
            and event.reason
            == ("review_observation" if event.outcome == "supports_review" else "evidence_conflict")
        )
        valid = bool(
            parent
            and accepted
            and submitted
            and values
            and rule
            and "property_verifier" in rule.reviewer_roles
            and paired
            and (head.category != "property_visit" or event.grant_id is None)
            and (
                head.category == "property_visit"
                or (event.reason != "visit_pending" and event.visit_grant_id is None)
            )
            and event.version == number
            and event.digest == digest(event)
            and event.previous_digest == (previous.digest if previous else None)
            and (event.version < 256 or event.action == "cancelled")
            and event.owner_id == parent.owner_id
            and event.owner_id != event.verifier_id
            and accepted.action == "accepted"
            and accepted.actor_user_id == accepted.assignee_user_id == event.verifier_id
            and submitted.action == "submitted"
            and submitted.actor_user_id == event.owner_id
            and accepted.review_version == submitted.version
            and accepted.context_digest == submitted.context_digest == event.context_digest
            and values.state == "recorded"
            and policy.digest == event.policy_digest
            and values.valid_from <= event.observed_at < event.expires_at <= values.valid_until
            and event.expires_at - event.observed_at <= timedelta(days=days(event.category))
            and accepted.created_at <= event.observed_at <= event.created_at
            and (previous is None or previous.created_at <= event.created_at)
        )
        if event.grant_id:
            grant = await database.get(EvidenceAccessGrant, event.grant_id)
            valid = valid and grant is not None
            if grant:
                reads = await access.history(database, grant)
                valid = (
                    valid
                    and grant.actor_id == event.verifier_id
                    and grant.property_id == head.property_id
                    and grant.category == source_category(head.category)
                    and grant.review_version == event.review_version
                    and grant.assignment_version == event.assignment_version
                    and grant.policy_version == event.policy_version
                    and grant.binding_digest == event.binding_digest
                    and any(
                        row.action == "read"
                        and event.observed_at - timedelta(minutes=15)
                        <= row.created_at
                        <= event.observed_at
                        for row in reads
                    )
                )
        if event.visit_grant_id:
            grant = await database.get(VisitPhotoAccessGrant, event.visit_grant_id)
            valid = valid and grant is not None
            if grant:
                reads = await visit_access.history(database, grant)
                valid = (
                    valid
                    and grant.actor_id == event.verifier_id
                    and grant.property_id == head.property_id
                    and grant.review_version == event.review_version
                    and grant.assignment_version == event.assignment_version
                    and grant.policy_version == event.policy_version
                    and grant.binding_digest == event.binding_digest
                    and any(
                        row.action == "read"
                        and event.observed_at - timedelta(minutes=15)
                        <= row.created_at
                        <= event.observed_at
                        for row in reads
                    )
                )
        if event.action not in DECIDED:
            valid = (
                valid
                and event.return_reason is None
                and event.review_grant_id is None
                and event.review_visit_grant_id is None
            )
        if event.action == "draft":
            valid = (
                valid
                and event.actor_id == event.verifier_id
                and event.created_at == event.observed_at
                and accepted.due_at is not None
                and event.created_at < accepted.due_at
                and (previous is None or previous.action != "submitted")
            )
        else:
            valid = (
                valid
                and previous is not None
                and all(getattr(event, key) == getattr(previous, key) for key in SNAPSHOT)
            )
            if event.action == "submitted":
                valid = (
                    valid
                    and previous.action == "draft"
                    and event.actor_id == event.verifier_id
                    and event.created_at < event.expires_at
                    and accepted.due_at is not None
                    and event.created_at < accepted.due_at
                )
            elif event.action == "withdrawn":
                valid = valid and previous.action in ACTIVE and event.actor_id == event.verifier_id
            elif event.action == "cancelled":
                valid = valid and previous.action in SETTLED
            elif event.action in DECIDED:
                valid = (
                    valid
                    and previous.action == "submitted"
                    and accepted.due_at is not None
                    and event.created_at < accepted.due_at
                    and event.created_at < event.expires_at
                    and await review_valid(database, event)
                )
            else:
                valid = False
        if not valid:
            raise HTTPException(503, "Finding history is unavailable.")
        previous = event
    if previous.digest != head.digest:
        raise HTTPException(503, "Finding history is unavailable.")
    return previous


async def review_valid(database, event):
    """An administrator decision by the duty's assigner, backed by their own recent read."""
    assigned = await database.scalar(
        select(VerificationAssignmentEvent).where(
            VerificationAssignmentEvent.property_id == event.property_id,
            VerificationAssignmentEvent.version == event.assignment_version - 1,
        )
    )
    if not (
        assigned
        and assigned.action == "assigned"
        and assigned.assignee_user_id == event.verifier_id
        and event.actor_id == assigned.actor_user_id
        and event.actor_id not in {event.verifier_id, event.owner_id}
    ):
        return False
    if event.action == "returned":
        return (
            event.return_reason in RETURN_REASONS
            and event.review_grant_id is None
            and event.review_visit_grant_id is None
        )
    if event.return_reason is not None:
        return False
    if event.outcome == "not_established":
        return event.review_grant_id is None and event.review_visit_grant_id is None
    if event.grant_id:
        if event.review_visit_grant_id is not None or event.review_grant_id is None:
            return False
        grant = await database.get(EvidenceAccessGrant, event.review_grant_id)
        read_history = access.history
        same_kind = grant is not None and grant.category == source_category(event.category)
    else:
        if event.review_grant_id is not None or event.review_visit_grant_id is None:
            return False
        grant = await database.get(VisitPhotoAccessGrant, event.review_visit_grant_id)
        read_history = visit_access.history
        same_kind = grant is not None
    if not same_kind:
        return False
    reads = await read_history(database, grant)
    return (
        grant.actor_id == event.actor_id
        and grant.property_id == event.property_id
        and grant.review_version == event.review_version
        and grant.assignment_version == event.assignment_version
        and grant.policy_version == event.policy_version
        and grant.binding_digest == event.binding_digest
        and any(
            row.action == "read"
            and event.created_at - timedelta(minutes=15) <= row.created_at <= event.created_at
            for row in reads
        )
    )


async def context(database, actor, property_id, category, settings):
    if not settings.field_findings_synthetic or not await field_visit.synthetic_mode(
        database, settings
    ):
        raise HTTPException(
            503,
            "Verification findings are disabled. Only generated test observations are available.",
        )
    ctx = await access.context(database, actor, property_id, source_category(category), settings)
    if category == "property_visit":
        rule = next(
            (r for r in evidence_policy.values(ctx[4]).rules if r.category == "visit_evidence"),
            None,
        )
        if rule is None or "property_verifier" not in rule.reviewer_roles:
            raise HTTPException(403, "Visit findings are not authorized by the current policy.")
    access.check_time(settings, ctx[-1])
    return ctx


async def visit_context(database, actor, property_id, settings):
    """Visit-photo viewing context, or None while that separate capability is unavailable."""
    if not settings.visit_photo_synthetic_access:
        return None
    try:
        return await visit_access.context(database, actor, property_id, settings)
    except HTTPException as error:
        if error.status_code not in {403, 503}:
            raise
        return None


async def load(database, actor, property_id, category, settings):
    ctx = await context(database, actor, property_id, category, settings)
    visits = {}
    if category == "property_visit":
        # Visit photographs lock before the finding head, matching lifecycle cancellation.
        visit_ctx = await visit_context(database, actor, property_id, settings)
        if visit_ctx is not None:
            visits = await visit_access.current_items(database, visit_ctx, settings)
    head = await database.get(
        VerificationFinding, (property_id, category), with_for_update=True, populate_existing=True
    )
    event = await history(database, head) if head else None
    grant = (
        await database.get(EvidenceAccessGrant, event.grant_id)
        if event and event.grant_id
        else None
    )
    visit_grant = (
        await database.get(VisitPhotoAccessGrant, event.visit_grant_id)
        if event and event.visit_grant_id
        else None
    )
    resource_id = (
        grant.photo_id or grant.page_id if grant else visit_grant.page_id if visit_grant else None
    )
    bound = bool(
        event
        and event.review_version == ctx[2].review_version
        and event.assignment_version == ctx[3].version
        and event.context_digest == ctx[2].context_digest
        and event.policy_version == ctx[4].version
        and event.policy_digest == ctx[4].digest
        and event.verifier_id == ctx[3].assignee_user_id
    )
    if bound and grant:
        try:
            item = await access.resource(
                database, ctx, source_category(category), resource_id, settings
            )
            bound = event.binding_digest == item["binding"]
        except HTTPException as error:
            if error.status_code not in {404, 409}:
                raise
            bound = False
    if bound and visit_grant:
        item = visits.get(visit_grant.page_id)
        bound = item is not None and event.binding_digest == item["binding"]
    choices = (
        [{"id": key, "page": 1} for key in visits]
        if category == "property_visit"
        else await access.choices(database, ctx, source_category(category), settings)
    )
    recent = True
    if grant:
        recent = await recently_read(database, actor, grant, access.history)
    elif visit_grant:
        recent = await recently_read(database, actor, visit_grant, visit_access.history)
    access.check_time(settings, ctx[-1])
    timestamp = now()
    effective = event.action if event else "not_started"
    if event and event.action in SETTLED:
        effective = (
            "stale" if not bound else "expired" if timestamp >= event.expires_at else event.action
        )
    current = effective in SETTLED and event is not None and now() < event.expires_at
    room = not head or head.version < 255
    result = event.action if event and event.action in DECIDED else "unreviewed"
    response = FindingDetail(
        category=category,
        version=head.version if head else 0,
        state=event.action if event else "not_started",
        effective_state=effective,
        outcome=event.outcome if event else None,
        reason=event.reason if event else None,
        resource_id=resource_id,
        observed_at=event.observed_at if event else None,
        expires_at=event.expires_at if event else None,
        choices=choices,
        can_save=bool(room and (not event or event.action != "submitted")),
        can_submit=bool(room and current and event.action == "draft" and recent),
        can_withdraw=bool(
            room and event and event.action in ACTIVE and event.verifier_id == actor.user.id
        ),
        review_result=result,
        return_reason=event.return_reason if event else None,
        check_passed=bool(
            current and event.action == "accepted" and event.outcome == "supports_review"
        ),
        check_failed=bool(
            current and event.action == "accepted" and event.outcome == "inconsistent"
        ),
    )
    return response, ctx, head, event, visits


async def recently_read(database, actor, grant, read_history):
    """A same-session authorized read from the preceding fifteen minutes."""
    receipts = await read_history(database, grant)
    return grant.session_id == actor.record.id and any(
        e.action == "read" and now() - timedelta(minutes=15) <= e.created_at <= now()
        for e in receipts
    )


async def checklist(database, actor, property_id, settings):
    items = []
    for category in CATEGORIES:
        response, ctx, *_ = await load(database, actor, property_id, category, settings)
        items.append(response)
    access.check_time(settings, ctx[-1])
    return FindingChecklist(
        property_id=property_id,
        assignment_version=ctx[3].version,
        review_version=ctx[2].review_version,
        context_digest=ctx[2].context_digest,
        server_time=now(),
        deadline=ctx[-1],
        items=items,
    )


async def reviewer_read(database, actor, event):
    """The administrator's own same-session recent read of the finding's exact source."""
    if event.outcome == "not_established":
        return None
    model, read_history = (
        (EvidenceAccessGrant, access.history)
        if event.grant_id
        else (VisitPhotoAccessGrant, visit_access.history)
    )
    records = list(
        (
            await database.scalars(
                select(model)
                .where(
                    model.actor_id == actor.user.id,
                    model.session_id == actor.record.id,
                    model.property_id == event.property_id,
                    model.binding_digest == event.binding_digest,
                    model.review_version == event.review_version,
                    model.assignment_version == event.assignment_version,
                    model.policy_version == event.policy_version,
                    model.created_at >= now() - timedelta(minutes=20),
                )
                .order_by(model.created_at.desc())
                .limit(10)
            )
        ).all()
    )
    for grant in records:
        if await recently_read(database, actor, grant, read_history):
            return grant
    return None


async def review_item(database, actor, property_id, category, settings):
    response, ctx, head, event, _ = await load(database, actor, property_id, category, settings)
    decidable = bool(response.effective_state == "submitted" and head.version < 255)
    read = await reviewer_read(database, actor, event) if decidable else None
    needs_read = bool(event and event.outcome != "not_established")
    item = FindingReviewItem(
        category=category,
        version=response.version,
        state=response.state,
        effective_state=response.effective_state,
        outcome=response.outcome,
        reason=response.reason,
        resource_id=response.resource_id,
        observed_at=response.observed_at,
        expires_at=response.expires_at,
        review_result=response.review_result,
        return_reason=response.return_reason,
        check_passed=response.check_passed,
        check_failed=response.check_failed,
        source_read_required=needs_read,
        source_read=read is not None,
        can_accept=decidable and (not needs_read or read is not None),
        can_return=decidable,
    )
    return item, ctx, head, event, read


async def review(database, actor, property_id, settings):
    items = []
    for category in CATEGORIES:
        item, ctx, *_ = await review_item(database, actor, property_id, category, settings)
        items.append(item)
    access.check_time(settings, ctx[-1])
    return FindingReview(
        property_id=property_id,
        assignment_version=ctx[3].version,
        review_version=ctx[2].review_version,
        context_digest=ctx[2].context_digest,
        server_time=now(),
        deadline=ctx[-1],
        items=items,
    )


def expected(payload, current, ctx):
    if (
        payload.expected_version,
        payload.expected_assignment_version,
        payload.expected_review_version,
        payload.expected_context,
    ) != (current.version, ctx[3].version, ctx[2].review_version, ctx[2].context_digest):
        raise HTTPException(409, "The finding or review changed. Reload the checklist.")


async def recent_source(database, actor, ctx, category, resource_id, settings):
    item = await access.resource(database, ctx, source_category(category), resource_id, settings)
    records = list(
        (
            await database.scalars(
                select(EvidenceAccessGrant)
                .where(
                    EvidenceAccessGrant.actor_id == actor.user.id,
                    EvidenceAccessGrant.session_id == actor.record.id,
                    EvidenceAccessGrant.property_id == ctx[1].id,
                    EvidenceAccessGrant.category == source_category(category),
                    EvidenceAccessGrant.binding_digest == item["binding"],
                    EvidenceAccessGrant.created_at >= now() - timedelta(minutes=20),
                )
                .order_by(EvidenceAccessGrant.created_at.desc())
                .limit(10)
            )
        ).all()
    )
    for grant in records:
        events = await access.history(database, grant)
        reads = [e.created_at for e in events if e.action == "read"]
        if reads and now() - timedelta(minutes=15) <= max(reads) <= now():
            access.check_time(settings, item["deadline"])
            return grant, item["binding"], max(reads)
    raise HTTPException(
        409,
        (
            "Review this current image through the authorized viewer, then reload and save your"
            " finding."
        ),
    )


async def recent_visit_source(database, actor, ctx, visits, resource_id, settings):
    item = visits.get(resource_id)
    if item is None:
        raise HTTPException(
            409, "This visit photograph is no longer current. Reload the checklist."
        )
    records = list(
        (
            await database.scalars(
                select(VisitPhotoAccessGrant)
                .where(
                    VisitPhotoAccessGrant.actor_id == actor.user.id,
                    VisitPhotoAccessGrant.session_id == actor.record.id,
                    VisitPhotoAccessGrant.property_id == ctx[1].id,
                    VisitPhotoAccessGrant.page_id == resource_id,
                    VisitPhotoAccessGrant.binding_digest == item["binding"],
                    VisitPhotoAccessGrant.created_at >= now() - timedelta(minutes=20),
                )
                .order_by(VisitPhotoAccessGrant.created_at.desc())
                .limit(10)
            )
        ).all()
    )
    for grant in records:
        events = await visit_access.history(database, grant)
        reads = [e.created_at for e in events if e.action == "read"]
        if reads and now() - timedelta(minutes=15) <= max(reads) <= now():
            visit_access.check_time(settings, item["deadline"])
            return grant, item["binding"], max(reads)
    raise HTTPException(
        409,
        (
            "Review this current visit photograph through the authorized viewer, then reload and"
            " save your finding."
        ),
    )


async def append(database, parent_id, category, head, actor_id, action, snapshot):
    version = head.version + 1 if head else 1
    if version > (256 if action == "cancelled" else 255):
        raise HTTPException(409, "Finding history is full. No more observations may be added.")
    event = VerificationFindingEvent(
        property_id=parent_id,
        category=category,
        version=version,
        actor_id=actor_id,
        action=action,
        created_at=now(),
        previous_digest=head.digest if head else None,
        **snapshot,
    )
    if action == "draft":
        event.created_at = event.observed_at
    event.digest = digest(event)
    if head is None:
        head = VerificationFinding(
            property_id=parent_id, category=category, version=version, digest=event.digest
        )
        database.add(head)
    else:
        head.version, head.digest = version, event.digest
    await database.flush()
    database.add(event)
    await database.flush()
    return event


async def cancel_lifecycle(database, property_id, actor):
    for head in (
        await database.scalars(
            select(VerificationFinding)
            .where(VerificationFinding.property_id == property_id)
            .order_by(VerificationFinding.category)
            .with_for_update()
        )
    ).all():
        last = await history(database, head)
        if last.action in SETTLED:
            await append(
                database,
                property_id,
                head.category,
                head,
                actor.id,
                "cancelled",
                {key: getattr(last, key) for key in SNAPSHOT},
            )


async def recovery_findings(database):
    count = 0
    for head in (await database.scalars(select(VerificationFinding))).all():
        try:
            await history(database, head)
        except HTTPException:
            count += 1
    return count
