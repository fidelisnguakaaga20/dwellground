"""Agreed verifier compensation and payment status; never moves money or affects findings."""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.assignment import VerificationAssignment, VerificationAssignmentEvent
from app.models.compensation import VerificationCompensation, VerificationCompensationEvent
from app.models.verification_finding import VerificationFindingEvent
from app.schemas.compensation import CompensationItem, CompensationView
from app.services import assignment, field_visit
from app.services import evidence_access as access
from app.services.verification_finding import CATEGORIES

ACTIONS = {
    "agree": "agreed",
    "acknowledge": "acknowledged",
    "approve": "approved",
    "withhold": "withheld",
    "pay": "paid",
}
NEXT = {
    "agreed": {"acknowledged", "withheld"},
    "acknowledged": {"approved", "withheld"},
    "approved": {"paid", "withheld"},
}
FIXED = ("verifier_id", "assigner_id", "amount_kobo", "currency")
HASH_FIELDS = (
    "property_id",
    "assignment_version",
    "version",
    *FIXED,
    "actor_id",
    "action",
    "withhold_reason",
    "payment_reference",
    "created_at",
    "previous_digest",
)


def now():
    return datetime.now(UTC)


def digest(event):
    values = {name: getattr(event, name) for name in HASH_FIELDS}
    values["created_at"] = event.created_at.astimezone(UTC).isoformat()
    return access.digest(values)


def administrator(actor):
    return actor.roles == ["administrator"]


async def enabled(database, settings):
    if not settings.field_findings_synthetic or not await field_visit.synthetic_mode(
        database, settings
    ):
        raise HTTPException(
            503, "Compensation records are disabled. Only generated test duties are available."
        )


async def duty(database, property_id, version):
    """The accepted duty and the assignment it accepted, or None if they do not pair."""
    rows = {
        row.version: row
        for row in (
            await database.scalars(
                select(VerificationAssignmentEvent).where(
                    VerificationAssignmentEvent.property_id == property_id,
                    VerificationAssignmentEvent.version.in_((version - 1, version)),
                )
            )
        ).all()
    }
    accepted, assigned = rows.get(version), rows.get(version - 1)
    if not (
        accepted
        and assigned
        and accepted.action == "accepted"
        and assigned.action == "assigned"
        and accepted.actor_user_id == accepted.assignee_user_id == assigned.assignee_user_id
        and assigned.actor_user_id != accepted.assignee_user_id
        and assigned.review_version == accepted.review_version
    ):
        return None
    return accepted, assigned


async def reviewed(database, property_id, version, before=None):
    """Checks with an administrator-accepted finding under this duty, whatever the outcome."""
    query = select(func.count(func.distinct(VerificationFindingEvent.category))).where(
        VerificationFindingEvent.property_id == property_id,
        VerificationFindingEvent.assignment_version == version,
        VerificationFindingEvent.action == "accepted",
    )
    if before is not None:
        query = query.where(VerificationFindingEvent.created_at <= before)
    return await database.scalar(query)


async def history(database, head):
    events = list(
        (
            await database.scalars(
                select(VerificationCompensationEvent)
                .where(
                    VerificationCompensationEvent.property_id == head.property_id,
                    VerificationCompensationEvent.assignment_version == head.assignment_version,
                )
                .order_by(VerificationCompensationEvent.version)
                .limit(5)
            )
        ).all()
    )
    pair = await duty(database, head.property_id, head.assignment_version)
    if not events or len(events) != head.version or pair is None:
        raise HTTPException(503, "Compensation history is unavailable.")
    accepted, assigned = pair
    previous = None
    for number, event in enumerate(events, 1):
        valid = (
            event.version == number
            and event.digest == digest(event)
            and event.previous_digest == (previous.digest if previous else None)
            and event.verifier_id == accepted.assignee_user_id
            and event.assigner_id == assigned.actor_user_id
            and event.actor_id
            == (event.verifier_id if event.action == "acknowledged" else event.assigner_id)
            and event.currency == "NGN"
            and 100 <= event.amount_kobo <= 100_000_000
            and event.amount_kobo % 100 == 0
            and (event.withhold_reason is not None) == (event.action == "withheld")
            and (event.payment_reference is not None) == (event.action == "paid")
        )
        if previous is None:
            valid = valid and event.action == "agreed" and event.created_at >= accepted.created_at
        else:
            valid = (
                valid
                and event.action in NEXT.get(previous.action, set())
                and event.created_at >= previous.created_at
                and all(getattr(event, key) == getattr(previous, key) for key in FIXED)
            )
        if valid and event.action == "approved":
            count = await reviewed(
                database, head.property_id, head.assignment_version, event.created_at
            )
            valid = count == len(CATEGORIES)
        if not valid:
            raise HTTPException(503, "Compensation history is unavailable.")
        previous = event
    if previous.digest != head.digest:
        raise HTTPException(503, "Compensation history is unavailable.")
    return previous


async def related(database, actor, property_id):
    """Duties this administrator assigned or this verifier accepted, newest first."""
    pairs = []
    for accepted in (
        await database.scalars(
            select(VerificationAssignmentEvent)
            .where(
                VerificationAssignmentEvent.property_id == property_id,
                VerificationAssignmentEvent.action == "accepted",
            )
            .order_by(VerificationAssignmentEvent.version.desc())
            .limit(50)
        )
    ).all():
        pair = await duty(database, property_id, accepted.version)
        if pair and actor.user.id == (
            pair[1].actor_user_id if administrator(actor) else accepted.assignee_user_id
        ):
            pairs.append(pair)
    return pairs


async def item(database, actor, accepted, head, event):
    admin = administrator(actor)
    current = await database.get(
        VerificationAssignment, accepted.property_id, populate_existing=True
    )
    duty_current = bool(
        current
        and current.state == "accepted"
        and current.version == accepted.version
        and current.due_at is not None
        and now() < current.due_at
    )
    count = await reviewed(database, accepted.property_id, accepted.version)
    state = event.action if event else "not_agreed"
    return CompensationItem(
        assignment_version=accepted.version,
        version=head.version if head else 0,
        state=state,
        duty_current=duty_current,
        amount_kobo=event.amount_kobo if event else None,
        withhold_reason=event.withhold_reason if event else None,
        payment_reference=event.payment_reference if event else None,
        reviewed_checks=count,
        updated_at=event.created_at if event else None,
        can_agree=admin and event is None and duty_current,
        can_acknowledge=not admin and state == "agreed",
        can_approve=admin and state == "acknowledged" and count == len(CATEGORIES),
        can_withhold=admin and state in NEXT,
        can_pay=admin and state == "approved",
    )


async def view(database, actor, property_id, settings):
    await enabled(database, settings)
    admin = administrator(actor)
    if not admin:
        await assignment.ensure_verifier(database, actor.user)
    pairs = await related(database, actor, property_id)
    if not pairs:
        raise HTTPException(404, "Compensation record not found.")
    items = []
    for accepted, _ in pairs:
        head = await database.get(VerificationCompensation, (property_id, accepted.version))
        event = await history(database, head) if head else None
        row = await item(database, actor, accepted, head, event)
        if event is not None or row.can_agree:
            items.append(row)
    return CompensationView(
        property_id=property_id,
        role="administrator" if admin else "verifier",
        server_time=now(),
        items=items,
    )


async def act(database, actor, property_id, assignment_version, payload, settings):
    await enabled(database, settings)
    if not administrator(actor):
        await assignment.ensure_verifier(database, actor.user)
    pairs = await related(database, actor, property_id)
    pair = next((p for p in pairs if p[0].version == assignment_version), None)
    if pair is None:
        raise HTTPException(404, "Compensation record not found.")
    accepted, assigned = pair
    # The assignment head is share-locked before the compensation head; nothing locks the reverse.
    await database.get(
        VerificationAssignment,
        property_id,
        with_for_update={"read": True},
        populate_existing=True,
    )
    head = await database.get(
        VerificationCompensation,
        (property_id, assignment_version),
        with_for_update=True,
        populate_existing=True,
    )
    event = await history(database, head) if head else None
    current = await item(database, actor, accepted, head, event)
    if payload.expected_version != current.version:
        raise HTTPException(409, "The compensation record changed. Reload before continuing.")
    action = ACTIONS[payload.action]
    allowed = {
        "agreed": current.can_agree,
        "acknowledged": current.can_acknowledge,
        "approved": current.can_approve,
        "withheld": current.can_withhold,
        "paid": current.can_pay,
    }[action]
    if not allowed:
        raise HTTPException(
            409, "This step is not available for the current record. Reload before continuing."
        )
    record = VerificationCompensationEvent(
        property_id=property_id,
        assignment_version=assignment_version,
        version=head.version + 1 if head else 1,
        verifier_id=accepted.assignee_user_id,
        assigner_id=assigned.actor_user_id,
        actor_id=actor.user.id,
        action=action,
        amount_kobo=payload.amount_naira * 100 if action == "agreed" else event.amount_kobo,
        currency="NGN",
        withhold_reason=payload.withhold_reason,
        payment_reference=payload.payment_reference,
        created_at=now(),
        previous_digest=head.digest if head else None,
    )
    record.digest = digest(record)
    if head is None:
        database.add(
            VerificationCompensation(
                property_id=property_id,
                assignment_version=assignment_version,
                version=1,
                digest=record.digest,
            )
        )
        try:
            await database.flush()
        except IntegrityError as error:
            raise HTTPException(
                409, "Compensation was already agreed for this duty. Reload before continuing."
            ) from error
    else:
        head.version, head.digest = record.version, record.digest
        await database.flush()
    database.add(record)
    await database.flush()
    return await view(database, actor, property_id, settings)


async def recovery_findings(database):
    count = 0
    for head in (await database.scalars(select(VerificationCompensation))).all():
        try:
            await history(database, head)
        except HTTPException:
            count += 1
    return count
