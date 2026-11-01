"""Version-bound duties with no evidence access or completed checks."""

from fastapi import HTTPException
from sqlalchemy import exists, select

from app.models.assignment import VerificationAssignment, VerificationAssignmentEvent
from app.models.auth import StaffMfa, User, UserRole
from app.schemas.assignment import AssignmentDetail
from app.services import review, triage

ACTIVE = {"assigned", "accepted"}


def eligible_verifier():
    return (
        (User.status == "active")
        & exists(
            select(UserRole.user_id).where(
                UserRole.user_id == User.id, UserRole.role == "property_verifier"
            )
        )
        & ~exists(
            select(UserRole.user_id).where(
                UserRole.user_id == User.id, UserRole.role != "property_verifier"
            )
        )
        & exists(
            select(StaffMfa.user_id).where(
                StaffMfa.user_id == User.id, StaffMfa.confirmed_at.is_not(None)
            )
        )
    )


async def lock_verifier(database, actor, assignee_id):
    # This lock MUST precede the ordinary owner/property locks.
    verifier = await database.scalar(
        select(User)
        .where(User.id == assignee_id, User.id != actor.id, eligible_verifier())
        .with_for_update(key_share=True)
    )
    if verifier is None:
        raise HTTPException(404, "Eligible verifier not found.")
    # EXISTS predicates can use the statement snapshot from before a lock wait.
    # Re-read role/MFA eligibility after the user lock is actually held.
    current = await database.scalar(
        select(User.id).where(User.id == verifier.id, eligible_verifier())
    )
    if current is None:
        raise HTTPException(404, "Eligible verifier not found.")
    return verifier


async def ensure_verifier(database, actor):
    eligible = await database.scalar(
        select(User.id).where(User.id == actor.id, eligible_verifier())
    )
    if eligible is None:
        raise HTTPException(403, "An active separate verifier with completed MFA is required.")


async def load(database, actor, property_id, scanner, administrator):
    if not administrator:
        await ensure_verifier(database, actor)
        selected = await database.scalar(
            select(VerificationAssignment.assignee_user_id).where(
                VerificationAssignment.property_id == property_id
            )
        )
        if selected != actor.id:
            raise HTTPException(404, "Assignment not found.")
    owner, parent = await triage.target(database, actor, property_id)
    current = (await review.load(database, owner, parent, scanner)).response
    record = await database.get(
        VerificationAssignment, property_id, with_for_update=True, populate_existing=True
    )
    if not administrator and (record is None or record.assignee_user_id != actor.id):
        raise HTTPException(404, "Assignment not found.")
    bound = bool(
        record
        and record.review_version == current.version
        and record.context_digest == current.context_digest
        and current.effective_state == "submitted"
        and current.ready_for_submission
        and record.due_at is not None
        and current.server_time < record.due_at
    )
    state = record.state if record else "unassigned"
    response = AssignmentDetail(
        property_id=parent.id,
        version=record.version if record else 0,
        state=state,
        effective_state="stale" if record and state in ACTIVE and not bound else state,
        assignee_id=record.assignee_user_id if record else None,
        linked_review_version=record.review_version if record else None,
        review_version=current.version,
        context_digest=current.context_digest,
        can_assign=administrator
        and current.effective_state == "submitted"
        and current.ready_for_submission
        and state not in ACTIVE,
        can_cancel=administrator and state in ACTIVE,
        can_respond=not administrator and state == "assigned" and bound,
        server_time=current.server_time,
        availability_expires_at=current.availability_expires_at,
        updated_at=record.updated_at if record else None,
        due_at=record.due_at if record else None,
    )
    return response, record


def check_expected(payload, current):
    if (
        payload.expected_version != current.version
        or payload.expected_review_version != current.review_version
        or payload.expected_context != current.context_digest
    ):
        raise HTTPException(409, "This assignment or review changed. Reload current assignment.")


def check_deadline(current, enforce_due=False):
    now = review.utc_now()
    if current.availability_expires_at is None or now >= current.availability_expires_at:
        raise HTTPException(409, "Availability expired. Reload current assignment.")
    if enforce_due and (current.due_at is None or now >= current.due_at):
        raise HTTPException(409, "The assignment is overdue. Reload current assignment.")
    return now


def record_event(database, record, actor, reason=None):
    database.add(
        VerificationAssignmentEvent(
            property_id=record.property_id,
            version=record.version,
            review_version=record.review_version,
            context_digest=record.context_digest,
            assignee_user_id=record.assignee_user_id,
            actor_user_id=actor.id,
            action=record.state,
            reason=reason,
            due_at=record.due_at,
            created_at=record.updated_at,
        )
    )


async def cancel_lifecycle(database, property_id, actor, reason):
    from app.services.field_visit import cancel_lifecycle as cancel_visit
    from app.services.verification_finding import cancel_lifecycle as cancel_findings

    record = await database.get(VerificationAssignment, property_id, with_for_update=True)
    await cancel_visit(database, property_id, actor)
    await cancel_findings(database, property_id, actor)
    if record is not None and record.state in ACTIVE:
        record.version += 1
        record.state = "cancelled"
        record.updated_at = review.utc_now()
        record_event(database, record, actor, reason)
