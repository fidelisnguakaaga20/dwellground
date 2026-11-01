"""Synthetic appointment consent with retained exact-source history."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select, text

from app.core.config import BACKEND_DIRECTORY
from app.core.database import migration_heads
from app.models.assignment import VerificationAssignment, VerificationAssignmentEvent
from app.models.auth import User
from app.models.field_visit import FieldVisitEvent, FieldVisitSchedule
from app.models.property import Property
from app.models.review import ReviewEvent
from app.schemas.field_visit import VisitDetail
from app.services import assignment, review

ACTIVE = {"proposed", "consented"}
SNAPSHOT = (
    "assignment_version",
    "review_version",
    "context_digest",
    "owner_id",
    "verifier_id",
    "starts_at",
    "ends_at",
)
HASH_FIELDS = (
    "property_id",
    "version",
    *SNAPSHOT,
    "actor_id",
    "action",
    "created_at",
    "previous_digest",
)


def utc_now():
    return datetime.now(UTC)


def digest(event):
    def value(item):
        return (
            item.astimezone(UTC).isoformat()
            if isinstance(item, datetime)
            else str(item)
            if item is not None
            else None
        )

    content = {name: value(getattr(event, name)) for name in HASH_FIELDS}
    return hashlib.sha256(
        json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


async def history(database, head):
    events = list(
        (
            await database.scalars(
                select(FieldVisitEvent)
                .where(FieldVisitEvent.property_id == head.property_id)
                .order_by(FieldVisitEvent.version)
                .limit(257)
            )
        ).all()
    )
    if not events or len(events) != head.version or len(events) > 256:
        raise HTTPException(503, "Visit history is unavailable.")
    parent = await database.get(Property, head.property_id)
    previous = None
    for number, event in enumerate(events, 1):
        source = await database.scalar(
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
        assigned = await database.scalar(
            select(VerificationAssignmentEvent).where(
                VerificationAssignmentEvent.property_id == head.property_id,
                VerificationAssignmentEvent.version == event.assignment_version - 1,
            )
        )
        valid = (
            event.version == number
            and (event.version < 256 or event.action == "cancelled")
            and event.digest == digest(event)
            and event.previous_digest == (previous.digest if previous else None)
            and parent is not None
            and event.owner_id == parent.owner_id
            and event.owner_id != event.verifier_id
            and source is not None
            and source.action == "accepted"
            and source.actor_user_id == source.assignee_user_id == event.verifier_id
            and source.review_version == event.review_version
            and source.context_digest == event.context_digest
            and assigned is not None
            and assigned.action == "assigned"
            and assigned.actor_user_id not in {event.owner_id, event.verifier_id}
            and assigned.assignee_user_id == event.verifier_id
            and assigned.review_version == event.review_version
            and assigned.context_digest == event.context_digest
            and assigned.due_at == source.due_at
            and assigned.created_at <= source.created_at
            and source.created_at <= event.created_at
            and source.due_at is not None
            and event.ends_at <= source.due_at
            and submitted is not None
            and submitted.action == "submitted"
            and submitted.actor_user_id == event.owner_id
            and submitted.context_digest == event.context_digest
            and event.starts_at < event.ends_at <= event.starts_at + timedelta(hours=2)
            and (previous is None or previous.created_at <= event.created_at)
        )
        if event.action == "proposed":
            valid = (
                valid and event.actor_id == event.verifier_id and event.created_at < event.starts_at
            )
        else:
            valid = (
                valid
                and previous is not None
                and all(getattr(event, key) == getattr(previous, key) for key in SNAPSHOT)
            )
            if event.action in {"consented", "declined"}:
                valid = (
                    valid
                    and previous.action == "proposed"
                    and event.actor_id == event.owner_id
                    and event.created_at < event.starts_at
                )
            elif event.action == "cancelled":
                # Lifecycle cancellation may be by another authorized administrator.
                # Historical actor roles are not inferred from their current roles.
                valid = valid and previous.action in ACTIVE
            else:
                valid = False
        if not valid:
            raise HTTPException(503, "Visit history is unavailable.")
        previous = event
    if previous.digest != head.digest:
        raise HTTPException(503, "Visit history is unavailable.")
    return previous


async def synthetic_mode(database, settings):
    if not settings.field_visits_synthetic:
        return False
    if not await owned_test_database(database, settings):
        raise HTTPException(503, "Synthetic visit scheduling is unavailable.")
    return True


async def owned_test_database(database, settings):
    from app.models import Base

    actual = await database.scalar(text("SELECT current_database()"))
    directory = await database.scalar(text("SHOW data_directory"))
    heads = set((await database.execute(text("SELECT version_num FROM alembic_version"))).scalars())
    tables = set(
        (
            await database.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            )
        ).scalars()
    )
    actual_path, expected_path, current_heads = await asyncio.gather(
        asyncio.to_thread(Path(directory).resolve),
        asyncio.to_thread((BACKEND_DIRECTORY.parent / ".local/postgres/data").resolve),
        asyncio.to_thread(migration_heads),
    )
    return (
        settings.environment == "test"
        and actual == "dwellground_auth_test"
        and actual_path == expected_path
        and heads == current_heads
        and tables <= {"alembic_version", *Base.metadata.tables}
    )


async def load(database, actor, property_id, settings, owner_view):
    if owner_view:
        from app.services.property import owned

        parent = await owned(database, actor, property_id)
        owner = actor
        current = (await review.load(database, owner, parent, settings.media_scanner)).response
        duty = await database.get(
            VerificationAssignment, property_id, with_for_update=True, populate_existing=True
        )
        eligible = (
            duty is not None
            and await database.scalar(
                select(User.id).where(
                    User.id == duty.assignee_user_id, assignment.eligible_verifier()
                )
            )
            is not None
        )
        accepted = bool(
            duty
            and duty.state == "accepted"
            and eligible
            and duty.review_version == current.version
            and duty.context_digest == current.context_digest
        )
    else:
        # lookup_session already holds the verifier identity before owner/property locks.
        detail, duty = await assignment.load(
            database, actor, property_id, settings.media_scanner, False
        )
        parent = await database.get(Property, property_id)
        owner = await database.get(User, parent.owner_id)
        current = (await review.load(database, owner, parent, settings.media_scanner)).response
        accepted = detail.effective_state == "accepted"
    mode = await synthetic_mode(database, settings)
    fictional = owner.email_verified_at is not None and owner.email.rsplit("@", 1)[-1] in {
        "example.com",
        "example.net",
        "example.org",
    }
    head = await database.get(
        FieldVisitSchedule, property_id, with_for_update=True, populate_existing=True
    )
    event = await history(database, head) if head else None
    deadlines = [
        value
        for value in (current.availability_expires_at, duty.due_at if duty else None)
        if value is not None
    ]
    deadline = min(deadlines) if len(deadlines) == 2 else None
    now = utc_now()  # Recheck after all awaited context/history/eligibility reads.
    operational = bool(
        mode
        and fictional
        and parent.state == "draft"
        and accepted
        and current.effective_state == "submitted"
        and current.ready_for_submission
        and deadline
        and now < deadline
    )
    bound = bool(
        operational
        and event
        and event.assignment_version == duty.version
        and event.review_version == current.version
        and event.context_digest == current.context_digest
        and event.verifier_id == duty.assignee_user_id
    )
    state = event.action if event else "unplanned"
    effective = state
    if event and state in ACTIVE:
        expires = event.starts_at if state == "proposed" else event.ends_at
        effective = "stale" if not bound else "expired" if now >= expires else state
    future = bool(bound and now < event.starts_at)
    available = not head or head.version < 255
    response = VisitDetail(
        property_id=property_id,
        version=head.version if head else 0,
        assignment_version=duty.version if duty else 0,
        review_version=current.version,
        context_digest=current.context_digest,
        state=state,
        effective_state=effective,
        starts_at=event.starts_at if event else None,
        ends_at=event.ends_at if event else None,
        deadline=deadline,
        server_time=now,
        can_propose=bool(not owner_view and operational and available),
        can_consent=bool(owner_view and future and state == "proposed" and available),
        can_decline=bool(owner_view and future and state == "proposed" and available),
        can_cancel=bool(owner_view and event and state in ACTIVE and head.version < 256),
        synthetic_mode=mode,
    )
    return response, head, event, owner, duty


def check_expected(payload, view):
    if (
        payload.expected_version,
        payload.expected_assignment_version,
        payload.expected_review_version,
        payload.expected_context,
    ) != (view.version, view.assignment_version, view.review_version, view.context_digest):
        raise HTTPException(409, "The visit or assignment changed. Reload before continuing.")


async def append(database, parent_id, head, previous, actor_id, action, snapshot):
    number = head.version + 1 if head else 1
    if number > (256 if action == "cancelled" else 255):
        raise HTTPException(409, "Visit history is full. No further proposals are available.")
    event = FieldVisitEvent(
        property_id=parent_id,
        version=number,
        actor_id=actor_id,
        action=action,
        created_at=utc_now(),
        previous_digest=head.digest if head else None,
        **snapshot,
    )
    event.digest = digest(event)
    if head is None:
        head = FieldVisitSchedule(property_id=parent_id, version=number, digest=event.digest)
        database.add(head)
    else:
        head.version, head.digest = number, event.digest
    await database.flush()
    database.add(event)
    await database.flush()
    if action != "consented":
        from app.services.visit_photo import cancel_lifecycle

        await cancel_lifecycle(database, parent_id, actor_id)
    return event


async def cancel_lifecycle(database, property_id, actor):
    head = await database.get(
        FieldVisitSchedule, property_id, with_for_update=True, populate_existing=True
    )
    if head:
        last = await history(database, head)
        if last.action in ACTIVE:
            await append(
                database,
                property_id,
                head,
                last,
                actor.id,
                "cancelled",
                {name: getattr(last, name) for name in SNAPSHOT},
            )


async def recovery_findings(database):
    count = 0
    for head in (await database.scalars(select(FieldVisitSchedule))).all():
        try:
            await history(database, head)
        except HTTPException:
            count += 1
    return count
