"""Reviewed written observations; public reads recompute coverage and freshness."""

import hashlib
import json
import re
import unicodedata
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select, union_all
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.models.area_observation import (
    AreaAssignment,
    AreaAssignmentEvent,
    AreaCorrection,
    AreaCorrectionEvent,
    AreaObservation,
    AreaObservationEvent,
)
from app.models.geography import GeographyNode
from app.schemas.area_observation import (
    CategoryCoverage,
    CorroborationCandidate,
    ObservationDetail,
    ObservationQueueItem,
    PublicArea,
    PublicAreaDetail,
    PublicObservation,
)
from app.services import field_visit, pilot

# SRS section 17 where set; amenities and drainage use a proposed operating default.
REVIEW_DAYS = {
    "road_access": 90,
    "transport": 60,
    "commuting": 30,
    "amenities": 90,
    "water": 60,
    "electricity": 60,
    "drainage": 90,
}
MAX_BODY = 1000
MIN_BODY = 20
PAGE_SIZE = 20
LAGOS_OFFSET = timedelta(hours=1)
NUMERIC_CATEGORIES = {"transport", "commuting"}
CONTACT = re.compile(
    r"[^\s@]+@[^\s@]+\.[^\s@]+|(?<!\w)@\w|https?://|\bwww\.|\b[\w-]+\.(?:com|ng|org|net|io|co)\b"
    r"|(?:\+?\d[\s().-]*){7,}",
    re.IGNORECASE,
)
CLAIM = re.compile(
    r"\b(?:flood[\s-]*free|never\s+floods?|no\s+flood\w*|does\s*(?:not|n.t)\s+flood"
    r"|safe\s+(?:area|neighbou?rhood|place|estate)|completely\s+safe|guaranteed?"
    r"|crime[\s-]*free|all[\s-]*day|year[\s-]*round|round[\s-]*the[\s-]*clock)\b"
    r"|\b24\s*/\s*7\b",
    re.IGNORECASE,
)
MONEY = re.compile(
    r"₦|\bngn\b|\bnaira\b|\bkobo\b|\bn\s?\d|\d\s*k\b"
    r"|\b(?:fares?|costs?|charges?|pays?|prices?)\b[^.;]{0,24}\d"
    r"|\d[\d,.]*\s*(?:each|per\s+(?:person|trip|ride|seat))\b"
    r"|(?<![a-z])\d[\d,]{2,}",
    re.IGNORECASE,
)
DURATION = re.compile(
    r"\b(?:mins?|minutes?|hrs?|hours?)\b|\d\s*(?:h|m)\b|\bquarter\s+of\s+an\b", re.IGNORECASE
)


def now():
    return datetime.now(UTC)


def local_date(moment):
    return (moment + LAGOS_OFFSET).date()


def clean_body(value):
    if any(
        unicodedata.category(character) in {"Cc", "Cf"} and not character.isspace()
        for character in value
    ):
        raise HTTPException(422, "Remove control or hidden characters from the note.")
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    if not MIN_BODY <= len(text) <= MAX_BODY:
        raise HTTPException(422, f"Write between {MIN_BODY} and {MAX_BODY} characters.")
    return text


def check_body(category, text):
    if CONTACT.search(text):
        raise HTTPException(422, "Remove email addresses, phone numbers, handles and links.")
    if CLAIM.search(text):
        raise HTTPException(
            422, "Describe what was observed. Do not claim safety, guarantees or constant supply."
        )
    if category in NUMERIC_CATEGORIES and MONEY.search(text):
        raise HTTPException(422, "Do not include fares or amounts of money in this note.")
    if category in NUMERIC_CATEGORIES and DURATION.search(text):
        raise HTTPException(422, "Do not include journey times in this note.")


async def writes_enabled(database, settings):
    if not settings.area_observations_synthetic or not await field_visit.owned_test_database(
        database, settings
    ):
        raise HTTPException(
            503, "Area observations are disabled pending approved operating arrangements."
        )


def digest(row, sequence, action, actor_id, reason, moment, previous):
    payload = {
        "id": str(row.id),
        "node": str(row.node_id),
        "category": row.category,
        "source_type": row.source_type,
        "method": row.method,
        "scope": row.scope,
        "body": row.body,
        "observed_on": row.observed_on.isoformat(),
        "review_due_on": row.review_due_on.isoformat(),
        "replaces": str(row.replaces_id) if row.replaces_id else None,
        "submitter": str(row.submitter_id),
        "created_at": row.created_at.astimezone(UTC).isoformat(),
        "sequence": sequence,
        "action": action,
        "actor": str(actor_id),
        "reason": reason,
        "at": moment.astimezone(UTC).isoformat(),
        "previous": previous,
    }
    # Optional links join the chain only when present, so earlier digests stay valid.
    if row.assignment_id:
        payload["assignment"] = str(row.assignment_id)
    if action == "approved" and row.corroborates_id:
        payload["corroborates"] = str(row.corroborates_id)
    return chain_digest(payload)


def chain_digest(payload):
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


async def record(database, row, sequence, action, actor_id, moment, reason=None):
    previous = await database.scalar(
        select(AreaObservationEvent.digest).where(
            AreaObservationEvent.observation_id == row.id,
            AreaObservationEvent.sequence == sequence - 1,
        )
    )
    database.add(
        AreaObservationEvent(
            observation_id=row.id,
            sequence=sequence,
            action=action,
            actor_id=actor_id,
            reason=reason,
            created_at=moment,
            digest=digest(row, sequence, action, actor_id, reason, moment, previous),
        )
    )
    await database.flush()


def assignment_digest(row, sequence, action, actor_id, moment, previous):
    return chain_digest(
        {
            "id": str(row.id),
            "node": str(row.node_id),
            "category": row.category,
            "assignee": str(row.assignee_id),
            "assigned_by": str(row.assigned_by_id),
            "replaces": str(row.replaces_id) if row.replaces_id else None,
            "due_on": row.due_on.isoformat(),
            "created_at": row.created_at.astimezone(UTC).isoformat(),
            "sequence": sequence,
            "action": action,
            "actor": str(actor_id),
            "at": moment.astimezone(UTC).isoformat(),
            "previous": previous,
        }
    )


async def record_assignment(database, row, sequence, action, actor_id, moment):
    previous = await database.scalar(
        select(AreaAssignmentEvent.digest).where(
            AreaAssignmentEvent.assignment_id == row.id,
            AreaAssignmentEvent.sequence == sequence - 1,
        )
    )
    database.add(
        AreaAssignmentEvent(
            assignment_id=row.id,
            sequence=sequence,
            action=action,
            actor_id=actor_id,
            created_at=moment,
            digest=assignment_digest(row, sequence, action, actor_id, moment, previous),
        )
    )
    await database.flush()


async def lock_assignment(database, assignment_id):
    # Lock order: assignment, observation, related observations, correction requests.
    return await database.get(
        AreaAssignment, assignment_id, with_for_update=True, populate_existing=True
    )


async def close_assignment(database, row, state, actor_id, moment):
    row.state, row.version, row.closed_at = state, 2, moment
    await database.flush()
    await record_assignment(database, row, 2, state, actor_id, moment)


def correction_digest(row, sequence, action, actor_id, reason, moment, previous):
    return chain_digest(
        {
            "id": str(row.id),
            "observation": str(row.observation_id),
            "requester": str(row.requester_id),
            "request_reason": row.reason,
            "body": row.body,
            "created_at": row.created_at.astimezone(UTC).isoformat(),
            "sequence": sequence,
            "action": action,
            "actor": str(actor_id),
            "reason": reason,
            "at": moment.astimezone(UTC).isoformat(),
            "previous": previous,
        }
    )


async def record_correction(database, row, sequence, action, actor_id, moment, reason=None):
    previous = await database.scalar(
        select(AreaCorrectionEvent.digest).where(
            AreaCorrectionEvent.correction_id == row.id,
            AreaCorrectionEvent.sequence == sequence - 1,
        )
    )
    database.add(
        AreaCorrectionEvent(
            correction_id=row.id,
            sequence=sequence,
            action=action,
            actor_id=actor_id,
            reason=reason,
            created_at=moment,
            digest=correction_digest(row, sequence, action, actor_id, reason, moment, previous),
        )
    )
    await database.flush()


async def move_correction(database, row, action, actor_id, moment, reason=None):
    row.state, row.version = action, row.version + 1
    row.handled_by_id, row.dismissal_reason = actor_id, reason
    await database.flush()
    await record_correction(database, row, row.version, action, actor_id, moment, reason)


async def supersede_requests(database, observation_id, actor_id, moment):
    rows = (
        await database.scalars(
            select(AreaCorrection)
            .where(
                AreaCorrection.observation_id == observation_id,
                AreaCorrection.state.in_(("pending", "under_review")),
            )
            .order_by(AreaCorrection.id)
            .with_for_update()
        )
    ).all()
    for row in rows:
        await move_correction(database, row, "superseded", actor_id, moment)


def detail(row, place):
    return ObservationDetail(
        id=row.id,
        node_id=row.node_id,
        place=place,
        category=row.category,
        source_type=row.source_type,
        method=row.method,
        scope=row.scope,
        body=row.body,
        observed_on=row.observed_on,
        review_due_on=row.review_due_on,
        state=row.state,
        version=row.version,
        decision_reason=row.decision_reason,
        replaces_id=row.replaces_id,
        created_at=row.created_at,
    )


async def place_label(database, row):
    return await database.scalar(select(GeographyNode.label).where(GeographyNode.id == row.node_id))


async def locked(database, observation_id):
    row = await database.get(
        AreaObservation, observation_id, with_for_update=True, populate_existing=True
    )
    if row is None:
        raise HTTPException(404, "Observation not found.")
    return row


async def submit(database, actor, payload):
    body = clean_body(payload.body)
    check_body(payload.category, body)
    node = await database.get(GeographyNode, payload.node_id)
    if node is None:
        raise HTTPException(404, "Catalog place not found.")
    if node.kind not in {"neighborhood", "locality"}:
        raise HTTPException(422, "Select a neighborhood or estate/locality.")
    existing = await database.get(AreaObservation, payload.request_id)
    if existing is not None:
        # A lost response retries the same note; a reused reference never overwrites.
        if (
            existing.submitter_id != actor.id
            or existing.node_id != node.id
            or existing.category != payload.category
            or existing.body != body
        ):
            raise HTTPException(409, "This reference was already used. Reload before retrying.")
        return detail(existing, node.label)
    assignment = await database.scalar(
        select(AreaAssignment)
        .where(
            AreaAssignment.assignee_id == actor.id,
            AreaAssignment.node_id == node.id,
            AreaAssignment.category == payload.category,
            AreaAssignment.state == "open",
        )
        .with_for_update()
    )
    if assignment is None:
        raise HTTPException(409, "You have no open assignment for this place and category.")
    if assignment.replaces_id != payload.replaces_id:
        raise HTTPException(409, "This assignment changed. Reload before submitting.")
    if payload.replaces_id is not None:
        replaced = await locked(database, payload.replaces_id)
        if (
            replaced.state != "approved"
            or replaced.node_id != node.id
            or replaced.category != payload.category
        ):
            raise HTTPException(
                409, "A correction must match a current approved observation. Reload first."
            )
    moment = now()  # after awaited reads; a slow read cannot move the date window
    today = local_date(moment)
    if assignment.due_on < today:
        raise HTTPException(409, "This assignment is past its due date. Ask for a new one.")
    due = payload.observed_on + timedelta(days=REVIEW_DAYS[payload.category])
    if payload.observed_on > today:
        raise HTTPException(422, "The observation date cannot be in the future.")
    if due < today:
        raise HTTPException(422, "This observation is already past its review deadline.")
    values = dict(
        id=payload.request_id,
        node_id=node.id,
        node_kind=node.kind,
        category=payload.category,
        source_type=payload.source_type,
        method=payload.method,
        scope=payload.scope,
        body=body,
        observed_on=payload.observed_on,
        review_due_on=due,
        state="pending",
        version=1,
        replaces_id=payload.replaces_id,
        assignment_id=assignment.id,
        submitter_id=actor.id,
        created_at=moment,
    )
    try:
        async with database.begin_nested():
            result = await database.execute(
                insert(AreaObservation)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["id"])
            )
    except IntegrityError:
        raise HTTPException(
            409, "A note for this assignment or correction is already in review."
        ) from None
    row = await database.get(AreaObservation, payload.request_id)
    if not result.rowcount:
        raise HTTPException(409, "This reference was already used. Reload before retrying.")
    await record(database, row, 1, "submitted", actor.id, moment)
    return detail(row, node.label)


async def withdraw(database, actor, observation_id, expected_version):
    row = await locked(database, observation_id)
    if row.submitter_id != actor.id:
        raise HTTPException(404, "Observation not found.")
    if row.state != "pending" or row.version != expected_version:
        raise HTTPException(409, "This observation changed. Reload before withdrawing.")
    moment = now()
    row.state, row.version = "withdrawn", 2
    await database.flush()
    await record(database, row, 2, "withdrawn", actor.id, moment)
    return detail(row, await place_label(database, row))


async def corroboration_target(database, row, target, today):
    if (
        target.state != "approved"
        or target.node_id != row.node_id
        or target.category != row.category
        or target.submitter_id == row.submitter_id
        or target.id == row.replaces_id
        or target.review_due_on < today
    ):
        raise HTTPException(409, "That note cannot be recorded as independent support.")


async def decide(database, actor, observation_id, payload):
    assignment_id = await database.scalar(
        select(AreaObservation.assignment_id).where(AreaObservation.id == observation_id)
    )
    assignment = await lock_assignment(database, assignment_id) if assignment_id else None
    row = await locked(database, observation_id)
    if row.submitter_id == actor.id:
        raise HTTPException(403, "An independent reviewer must decide this observation.")
    if row.state != "pending" or row.version != payload.expected_version:
        raise HTTPException(409, "This observation changed. Reload before deciding.")
    if (payload.decision == "reject") != (payload.reason is not None):
        raise HTTPException(422, "Choose a reason when rejecting, and only when rejecting.")
    approve = payload.decision == "approve"
    if payload.corroborates_id is not None and not approve:
        raise HTTPException(422, "Independent support can only be recorded when approving.")
    linked = {payload.corroborates_id} if payload.corroborates_id else set()
    if approve and row.replaces_id:
        linked.add(row.replaces_id)
    related = {key: await locked(database, key) for key in sorted(linked, key=str)}
    replaced = related.get(row.replaces_id) if approve and row.replaces_id else None
    if replaced is not None and replaced.state != "approved":
        raise HTTPException(409, "The observation being corrected changed. Reload first.")
    moment = now()
    if payload.corroborates_id:
        await corroboration_target(
            database, row, related[payload.corroborates_id], local_date(moment)
        )
        row.corroborates_id = payload.corroborates_id
    row.state = "approved" if approve else "rejected"
    row.version, row.reviewer_id = 2, actor.id
    row.decision_reason, row.decided_at = payload.reason, moment
    await database.flush()
    await record(database, row, 2, row.state, actor.id, moment, payload.reason)
    if replaced is not None:
        replaced.state, replaced.version = "replaced", 3
        await database.flush()
        await record(database, replaced, 3, "replaced", actor.id, moment)
        await supersede_requests(database, replaced.id, actor.id, moment)
    if approve and assignment is not None and assignment.state == "open":
        await close_assignment(database, assignment, "completed", actor.id, moment)
    return detail(row, await place_label(database, row))


async def listing(database, condition, order, page):
    rows = (
        await database.execute(
            select(AreaObservation, GeographyNode.label)
            .join(GeographyNode, GeographyNode.id == AreaObservation.node_id)
            .where(condition)
            .order_by(*order)
            .offset((page - 1) * PAGE_SIZE)
            .limit(PAGE_SIZE + 1)
        )
    ).all()
    return [detail(row, label) for row, label in rows[:PAGE_SIZE]], len(rows) > PAGE_SIZE


async def queue_items(database, page):
    items, more = await listing(
        database,
        AreaObservation.state == "pending",
        (AreaObservation.created_at, AreaObservation.id),
        page,
    )
    today = local_date(now())
    result = []
    for item in items:
        submitter = await database.scalar(
            select(AreaObservation.submitter_id).where(AreaObservation.id == item.id)
        )
        rows = (
            await database.scalars(
                select(AreaObservation)
                .where(
                    AreaObservation.node_id == item.node_id,
                    AreaObservation.category == item.category,
                    AreaObservation.state == "approved",
                    AreaObservation.submitter_id != submitter,
                    AreaObservation.review_due_on >= today,
                )
                .order_by(AreaObservation.observed_on.desc(), AreaObservation.id)
                .limit(10)
            )
        ).all()
        result.append(
            ObservationQueueItem(
                **item.model_dump(),
                candidates=[
                    CorroborationCandidate(
                        id=row.id,
                        body=row.body,
                        source_type=row.source_type,
                        observed_on=row.observed_on,
                    )
                    for row in rows
                    if row.id != item.replaces_id
                ],
            )
        )
    return result, more


async def places(database, page):
    parent = aliased(GeographyNode)
    rows = (
        await database.execute(
            select(GeographyNode, parent.label)
            .join(parent, parent.id == GeographyNode.parent_id)
            .where(GeographyNode.kind.in_(("neighborhood", "locality")))
            .order_by(GeographyNode.label_key, GeographyNode.id)
            .offset((page - 1) * 50)
            .limit(51)
        )
    ).all()
    return [
        (node.id, f"{node.label}, {label}" if node.kind == "locality" else node.label)
        for node, label in rows[:50]
    ], len(rows) > 50


async def public_decision(database):
    try:
        revision = await pilot.current(database)
    except HTTPException:
        raise HTTPException(503, "Area guides are temporarily unavailable.") from None
    decision = pilot.values(revision) if revision else None
    return decision if pilot.effective(decision, now()) == "approved" else None


def area_nodes(decision, area_id):
    nodes = [AreaObservation.node_id == area_id]
    if decision.include_localities:
        nodes.append(
            AreaObservation.node_id.in_(
                select(GeographyNode.id).where(
                    GeographyNode.parent_id == area_id, GeographyNode.kind == "locality"
                )
            )
        )
    return or_(*nodes)


async def is_public(database, decision, note):
    if note.category not in decision.information_categories:
        return False
    if note.node_id in decision.neighborhood_ids:
        return True
    if not decision.include_localities:
        return False
    parent = await database.scalar(
        select(GeographyNode.parent_id).where(
            GeographyNode.id == note.node_id, GeographyNode.kind == "locality"
        )
    )
    return parent in decision.neighborhood_ids


async def note_labels(database, rows, today):
    """Recompute corroboration and dispute labels so neither can go stale."""
    ids = [row.id for row in rows]
    partner = aliased(AreaObservation)
    forward = select(AreaObservation.id.label("note")).join(
        partner, partner.id == AreaObservation.corroborates_id
    )
    current = partner.state == "approved", partner.review_due_on >= today
    linked = await database.scalars(
        union_all(
            forward.where(AreaObservation.id.in_(ids), *current),
            select(partner.corroborates_id.label("note")).where(
                partner.corroborates_id.in_(ids), *current
            ),
        )
    )
    supported = set(linked.all())
    requests = await database.execute(
        select(AreaCorrection.observation_id, AreaCorrection.state).where(
            AreaCorrection.observation_id.in_(ids),
            AreaCorrection.state.in_(("under_review", "upheld")),
        )
    )
    disputes = {}
    for note, state in requests.all():
        if state == "upheld" or note not in disputes:
            disputes[note] = "disputed" if state == "upheld" else "under_review"
    return supported, disputes


async def coverage(database, decision, area_id):
    rows = (
        await database.execute(
            select(
                AreaObservation.category,
                func.count(),
                func.max(AreaObservation.review_due_on),
                func.array_agg(AreaObservation.source_type.distinct()),
            )
            .where(area_nodes(decision, area_id), AreaObservation.state == "approved")
            .group_by(AreaObservation.category)
        )
    ).all()
    found = {row[0]: row for row in rows}
    today = local_date(now())  # after the awaited read
    result = []
    for category in REVIEW_DAYS:
        if category not in decision.information_categories:
            continue
        row = found.get(category)
        if row is None:
            status = "not_assessed"
        else:
            status = "present" if row[2] >= today else "outdated"
        result.append(
            CategoryCoverage(
                category=category,
                status=status,
                observation_count=row[1] if row else 0,
                source_types=sorted(row[3]) if row else [],
            )
        )
    return result


async def public_list(database):
    decision = await public_decision(database)
    if decision is None:
        return []
    nodes = (
        await database.scalars(
            select(GeographyNode)
            .where(GeographyNode.id.in_(decision.neighborhood_ids))
            .order_by(GeographyNode.label_key, GeographyNode.id)
        )
    ).all()
    return [
        PublicArea(
            id=node.id, label=node.label, coverage=await coverage(database, decision, node.id)
        )
        for node in nodes
    ]


async def public_detail(database, area_id, page):
    decision = await public_decision(database)
    node = await database.get(GeographyNode, area_id)
    if decision is None or node is None or area_id not in decision.neighborhood_ids:
        raise HTTPException(404, "Area guide not found.")
    rows = (
        await database.execute(
            select(AreaObservation, GeographyNode.label)
            .join(GeographyNode, GeographyNode.id == AreaObservation.node_id)
            .where(
                area_nodes(decision, area_id),
                AreaObservation.state == "approved",
                AreaObservation.category.in_(decision.information_categories),
            )
            .order_by(
                AreaObservation.category, AreaObservation.observed_on.desc(), AreaObservation.id
            )
            .offset((page - 1) * PAGE_SIZE)
            .limit(PAGE_SIZE + 1)
        )
    ).all()
    summary = await coverage(database, decision, node.id)
    today = local_date(now())  # after the awaited reads
    supported, disputes = await note_labels(database, [row for row, _ in rows[:PAGE_SIZE]], today)
    return PublicAreaDetail(
        id=node.id,
        label=node.label,
        coverage=summary,
        observations=[
            PublicObservation(
                id=row.id,
                place=label,
                category=row.category,
                body=row.body,
                source_type=row.source_type,
                method=row.method,
                scope=row.scope,
                observed_on=row.observed_on,
                reviewed_on=local_date(row.decided_at),
                review_due_on=row.review_due_on,
                freshness="current" if row.review_due_on >= today else "outdated",
                corroboration=(
                    "multiple_independent_sources" if row.id in supported else "one_source"
                ),
                dispute_state=disputes.get(row.id, "undisputed"),
                corrected=row.replaces_id is not None,
            )
            for row, label in rows[:PAGE_SIZE]
        ],
        page=page,
        has_more=len(rows) > PAGE_SIZE,
    )


FINAL_ACTIONS = {
    "pending": ("submitted", 1),
    "withdrawn": ("withdrawn", 2),
    "rejected": ("rejected", 2),
    "approved": ("approved", 2),
    "replaced": ("replaced", 3),
    "retracted": ("retracted", 3),
}
ASSIGNMENT_ACTIONS = {"open": ("assigned", 1), "completed": ("completed", 2)}
ASSIGNMENT_ACTIONS["cancelled"] = ("cancelled", 2)
CORRECTION_PATHS = {
    ("submitted",): "pending",
    ("submitted", "under_review"): "under_review",
    ("submitted", "upheld"): "upheld",
    ("submitted", "dismissed"): "dismissed",
    ("submitted", "superseded"): "superseded",
    ("submitted", "under_review", "upheld"): "upheld",
    ("submitted", "under_review", "dismissed"): "dismissed",
    ("submitted", "under_review", "superseded"): "superseded",
}


async def history_findings(database):
    """Recovery check of retained observations; never prints content."""
    findings = 0
    rows = (await database.scalars(select(AreaObservation).order_by(AreaObservation.id))).all()
    for row in rows:
        events = (
            await database.scalars(
                select(AreaObservationEvent)
                .where(AreaObservationEvent.observation_id == row.id)
                .order_by(AreaObservationEvent.sequence)
            )
        ).all()
        previous, valid = None, bool(events)
        for index, event in enumerate(events, 1):
            valid = valid and event.digest == digest(
                row, index, event.action, event.actor_id, event.reason, event.created_at, previous
            )
            valid = valid and event.sequence == index
            previous = event.digest
        action, length = FINAL_ACTIONS.get(row.state, (None, 0))
        if (
            not valid
            or events[0].action != "submitted"
            or events[0].actor_id != row.submitter_id
            or events[-1].action != action
            or len(events) != length
            or row.version != length
        ):
            findings += 1
        elif row.assignment_id and not await assignment_matches(database, row):
            findings += 1
    return findings + await work_findings(database)


async def assignment_matches(database, row):
    duty = await database.get(AreaAssignment, row.assignment_id)
    return (
        duty is not None
        and duty.assignee_id == row.submitter_id
        and duty.node_id == row.node_id
        and duty.category == row.category
        and duty.replaces_id == row.replaces_id
    )


async def work_findings(database):
    findings = 0
    duties = (await database.scalars(select(AreaAssignment).order_by(AreaAssignment.id))).all()
    for row in duties:
        events = (
            await database.scalars(
                select(AreaAssignmentEvent)
                .where(AreaAssignmentEvent.assignment_id == row.id)
                .order_by(AreaAssignmentEvent.sequence)
            )
        ).all()
        previous, valid = None, bool(events)
        for index, event in enumerate(events, 1):
            valid = valid and event.sequence == index
            valid = valid and event.digest == assignment_digest(
                row, index, event.action, event.actor_id, event.created_at, previous
            )
            previous = event.digest
        action, length = ASSIGNMENT_ACTIONS[row.state]
        if not valid or events[-1].action != action or len(events) != length:
            findings += 1
    requests = (await database.scalars(select(AreaCorrection).order_by(AreaCorrection.id))).all()
    for row in requests:
        events = (
            await database.scalars(
                select(AreaCorrectionEvent)
                .where(AreaCorrectionEvent.correction_id == row.id)
                .order_by(AreaCorrectionEvent.sequence)
            )
        ).all()
        previous, valid = None, bool(events)
        for index, event in enumerate(events, 1):
            valid = valid and event.sequence == index
            valid = valid and event.digest == correction_digest(
                row, index, event.action, event.actor_id, event.reason, event.created_at, previous
            )
            previous = event.digest
        path = tuple(event.action for event in events)
        if not valid or CORRECTION_PATHS.get(path) != row.state or row.version != len(events):
            findings += 1
    return findings
