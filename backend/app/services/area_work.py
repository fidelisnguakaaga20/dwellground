"""Reporter duties and private correction requests around reviewed observations."""

from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.models.area_observation import AreaAssignment, AreaCorrection, AreaObservation
from app.models.auth import StaffMfa, User, UserRole
from app.models.geography import GeographyNode
from app.schemas.area_work import AssignmentDetail, OwnCorrection, StaffCorrection
from app.services import area_observation as areas

MAX_DUE_DAYS = 90
PAGE_SIZE = 20
LIVE = ("pending", "under_review")


def eligible_reporter():
    return (
        (User.status == "active")
        & exists(
            select(UserRole.user_id).where(
                UserRole.user_id == User.id, UserRole.role == "field_reporter"
            )
        )
        & ~exists(
            select(UserRole.user_id).where(
                UserRole.user_id == User.id, UserRole.role != "field_reporter"
            )
        )
        & exists(
            select(StaffMfa.user_id).where(
                StaffMfa.user_id == User.id, StaffMfa.confirmed_at.is_not(None)
            )
        )
    )


async def reporters(database, page):
    rows = (
        await database.scalars(
            select(User.id)
            .where(eligible_reporter())
            .order_by(User.id)
            .offset((page - 1) * PAGE_SIZE)
            .limit(PAGE_SIZE + 1)
        )
    ).all()
    return rows[:PAGE_SIZE], len(rows) > PAGE_SIZE


async def lock_reporter(database, assignee_id):
    reporter = await database.scalar(
        select(User)
        .where(User.id == assignee_id, eligible_reporter())
        .with_for_update(key_share=True)
    )
    # EXISTS predicates can use the statement snapshot from before a lock wait.
    if reporter is None or not await database.scalar(
        select(User.id).where(User.id == reporter.id, eligible_reporter())
    ):
        raise HTTPException(404, "Eligible field reporter not found.")
    return reporter


def assignment_detail(row, place, note, today):
    return AssignmentDetail(
        id=row.id,
        assignee_id=row.assignee_id,
        node_id=row.node_id,
        place=place,
        category=row.category,
        replaces_id=row.replaces_id,
        replaces_body=note,
        due_on=row.due_on,
        overdue=row.state == "open" and row.due_on < today,
        state=row.state,
        version=row.version,
    )


async def assignment_view(database, row):
    place = await database.scalar(
        select(GeographyNode.label).where(GeographyNode.id == row.node_id)
    )
    note = None
    if row.replaces_id:
        note = await database.scalar(
            select(AreaObservation.body).where(AreaObservation.id == row.replaces_id)
        )
    return assignment_detail(row, place, note, areas.local_date(areas.now()))


async def create_assignment(database, actor, payload):
    existing = await database.get(AreaAssignment, payload.request_id)
    if existing is not None:
        if (
            existing.assigned_by_id != actor.id
            or existing.assignee_id != payload.assignee_id
            or existing.node_id != payload.node_id
            or existing.category != payload.category
            or existing.replaces_id != payload.replaces_id
        ):
            raise HTTPException(409, "This reference was already used. Reload before retrying.")
        return await assignment_view(database, existing)
    await lock_reporter(database, payload.assignee_id)
    node = await database.get(GeographyNode, payload.node_id)
    if node is None or node.kind not in {"neighborhood", "locality"}:
        raise HTTPException(422, "Select a neighborhood or estate/locality.")
    if payload.replaces_id is not None:
        replaced = await database.get(AreaObservation, payload.replaces_id)
        if (
            replaced is None
            or replaced.state != "approved"
            or replaced.node_id != node.id
            or replaced.category != payload.category
        ):
            raise HTTPException(409, "A correction must match a current approved note.")
    moment = areas.now()  # after awaited reads; a slow read cannot move the date window
    today = areas.local_date(moment)
    if not 0 <= (payload.due_on - today).days <= MAX_DUE_DAYS:
        raise HTTPException(422, f"Choose a due date within the next {MAX_DUE_DAYS} days.")
    try:
        async with database.begin_nested():
            result = await database.execute(
                insert(AreaAssignment)
                .values(
                    id=payload.request_id,
                    node_id=node.id,
                    node_kind=node.kind,
                    category=payload.category,
                    assignee_id=payload.assignee_id,
                    assigned_by_id=actor.id,
                    replaces_id=payload.replaces_id,
                    due_on=payload.due_on,
                    state="open",
                    version=1,
                    created_at=moment,
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )
    except IntegrityError:
        raise HTTPException(409, "An open assignment already covers this work.") from None
    if not result.rowcount:
        raise HTTPException(409, "This reference was already used. Reload before retrying.")
    row = await database.get(AreaAssignment, payload.request_id)
    await areas.record_assignment(database, row, 1, "assigned", actor.id, moment)
    return await assignment_view(database, row)


async def cancel_assignment(database, actor, assignment_id, expected_version):
    row = await areas.lock_assignment(database, assignment_id)
    if row is None:
        raise HTTPException(404, "Assignment not found.")
    if row.state != "open" or row.version != expected_version:
        raise HTTPException(409, "This assignment changed. Reload before cancelling.")
    in_review = await database.scalar(
        select(AreaObservation.id).where(
            AreaObservation.assignment_id == row.id, AreaObservation.state == "pending"
        )
    )
    if in_review is not None:
        raise HTTPException(409, "A note is in review. Decide it before cancelling.")
    await areas.close_assignment(database, row, "cancelled", actor.id, areas.now())
    return await assignment_view(database, row)


async def assignment_list(database, condition, page):
    rows = (
        await database.execute(
            select(AreaAssignment, GeographyNode.label, AreaObservation.body)
            .join(GeographyNode, GeographyNode.id == AreaAssignment.node_id)
            .outerjoin(AreaObservation, AreaObservation.id == AreaAssignment.replaces_id)
            .where(condition, AreaAssignment.state == "open")
            .order_by(AreaAssignment.due_on, AreaAssignment.id)
            .offset((page - 1) * PAGE_SIZE)
            .limit(PAGE_SIZE + 1)
        )
    ).all()
    today = areas.local_date(areas.now())  # after the awaited read
    return [
        assignment_detail(row, place, note, today) for row, place, note in rows[:PAGE_SIZE]
    ], len(rows) > PAGE_SIZE


def own_correction(row, place, category):
    return OwnCorrection(
        id=row.id,
        observation_id=row.observation_id,
        place=place,
        category=category,
        reason=row.reason,
        body=row.body,
        state=row.state,
        dismissal_reason=row.dismissal_reason,
        created_at=row.created_at,
    )


async def submit_correction(database, actor, payload):
    if actor.email_verified_at is None:
        raise HTTPException(403, "Verify your email address before requesting a correction.")
    body = areas.clean_body(payload.body)
    if areas.CONTACT.search(body):
        raise HTTPException(422, "Remove email addresses, phone numbers, handles and links.")
    existing = await database.get(AreaCorrection, payload.request_id)
    if existing is not None:
        if (
            existing.requester_id != actor.id
            or existing.observation_id != payload.observation_id
            or existing.reason != payload.reason
            or existing.body != body
        ):
            raise HTTPException(409, "This reference was already used. Reload before retrying.")
        note = await database.get(AreaObservation, existing.observation_id)
        return own_correction(existing, await areas.place_label(database, note), note.category)
    missing = HTTPException(404, "This note is not available.")
    decision = await areas.public_decision(database)
    if decision is None or await database.get(AreaObservation, payload.observation_id) is None:
        raise missing
    note = await areas.locked(database, payload.observation_id)
    if note.state != "approved" or not await areas.is_public(database, decision, note):
        raise missing
    moment = areas.now()
    try:
        async with database.begin_nested():
            result = await database.execute(
                insert(AreaCorrection)
                .values(
                    id=payload.request_id,
                    observation_id=note.id,
                    requester_id=actor.id,
                    reason=payload.reason,
                    body=body,
                    state="pending",
                    version=1,
                    created_at=moment,
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )
    except IntegrityError:
        raise HTTPException(409, "You already have an open request for this note.") from None
    if not result.rowcount:
        raise HTTPException(409, "This reference was already used. Reload before retrying.")
    row = await database.get(AreaCorrection, payload.request_id)
    await areas.record_correction(database, row, 1, "submitted", actor.id, moment)
    return own_correction(row, await areas.place_label(database, note), note.category)


async def own_corrections(database, actor, page):
    rows = (
        await database.execute(
            select(AreaCorrection, GeographyNode.label, AreaObservation.category)
            .join(AreaObservation, AreaObservation.id == AreaCorrection.observation_id)
            .join(GeographyNode, GeographyNode.id == AreaObservation.node_id)
            .where(AreaCorrection.requester_id == actor.id)
            .order_by(AreaCorrection.created_at.desc(), AreaCorrection.id)
            .offset((page - 1) * PAGE_SIZE)
            .limit(PAGE_SIZE + 1)
        )
    ).all()
    return [own_correction(*row) for row in rows[:PAGE_SIZE]], len(rows) > PAGE_SIZE


async def staff_corrections(database, condition, page):
    rows = (
        await database.execute(
            select(AreaCorrection, AreaObservation, GeographyNode.label)
            .join(AreaObservation, AreaObservation.id == AreaCorrection.observation_id)
            .join(GeographyNode, GeographyNode.id == AreaObservation.node_id)
            .where(condition)
            .order_by(AreaCorrection.created_at, AreaCorrection.id)
            .offset((page - 1) * PAGE_SIZE)
            .limit(PAGE_SIZE + 1)
        )
    ).all()
    return [
        StaffCorrection(
            id=row.id,
            observation_id=row.observation_id,
            node_id=note.node_id,
            place=place,
            category=note.category,
            note=note.body,
            reason=row.reason,
            body=row.body,
            state=row.state,
            version=row.version,
            created_at=row.created_at,
        )
        for row, note, place in rows[:PAGE_SIZE]
    ], len(rows) > PAGE_SIZE


async def correction_queue(database, page):
    return await staff_corrections(database, AreaCorrection.state.in_(LIVE), page)


async def upheld_corrections(database, page):
    """Upheld requests whose note still needs a replacement and has no open duty."""
    busy = exists(
        select(AreaAssignment.id).where(
            AreaAssignment.replaces_id == AreaCorrection.observation_id,
            AreaAssignment.state == "open",
        )
    )
    return await staff_corrections(
        database,
        (AreaCorrection.state == "upheld") & (AreaObservation.state == "approved") & ~busy,
        page,
    )


async def decide_correction(database, actor, correction_id, payload):
    observation_id = await database.scalar(
        select(AreaCorrection.observation_id).where(AreaCorrection.id == correction_id)
    )
    if observation_id is None:
        raise HTTPException(404, "Correction request not found.")
    note = await areas.locked(database, observation_id)
    row = await database.get(
        AreaCorrection, correction_id, with_for_update=True, populate_existing=True
    )
    if row.state not in LIVE or row.version != payload.expected_version:
        raise HTTPException(409, "This request changed. Reload before deciding.")
    if row.requester_id == actor.id:
        raise HTTPException(403, "An independent reviewer must handle this request.")
    if (payload.decision == "dismiss") != (payload.dismissal_reason is not None):
        raise HTTPException(422, "Choose a reason when dismissing, and only when dismissing.")
    if payload.retract and payload.decision != "uphold":
        raise HTTPException(422, "A note can only be retracted when upholding a request.")
    if payload.decision == "review" and row.state != "pending":
        raise HTTPException(409, "This request is already under review.")
    if payload.retract and note.state != "approved":
        raise HTTPException(409, "This note changed. Reload before deciding.")
    moment = areas.now()
    action = {"review": "under_review", "uphold": "upheld", "dismiss": "dismissed"}[
        payload.decision
    ]
    await areas.move_correction(database, row, action, actor.id, moment, payload.dismissal_reason)
    if payload.retract:
        note.state, note.version = "retracted", 3
        await database.flush()
        await areas.record(database, note, 3, "retracted", actor.id, moment)
        await areas.supersede_requests(database, note.id, actor.id, moment)
    place = await areas.place_label(database, note)
    return StaffCorrection(
        id=row.id,
        observation_id=note.id,
        node_id=note.node_id,
        place=place,
        category=note.category,
        note=note.body,
        reason=row.reason,
        body=row.body,
        state=row.state,
        version=row.version,
        created_at=row.created_at,
    )
