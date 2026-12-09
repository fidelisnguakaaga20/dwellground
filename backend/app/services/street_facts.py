"""Owners' street answers and renters' checks of them (SRS-A-004, decision 223).

Answers are the owner's own and unchecked. Only the tenant of a viewing recorded as
attended may check them, within the same 30 days as viewing feedback, once per question.
Agreements become a public count; disagreements stay private (SRS 21): the owner learns
which answer was questioned but never by whom, and staff see them in moderation.
"""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import delete, func, select

from app.models.auth import User
from app.models.property import Property
from app.models.street_facts import FACTS, StreetFactCheck, StreetFacts
from app.models.viewing import Viewing
from app.schemas.street_facts import (
    StaffDisputedAnswer,
    StreetAnswers,
    StreetCheckInput,
    StreetCheckStatus,
    StreetDetail,
)
from app.services.property import event

CHANGED = "These answers changed. Reload before saving."
OWNER_CHANGED = "The owner changed an answer. Reload the page and check again."
WINDOW_CLOSED = "You can check the owner's answers for 30 days after a viewing you attended."


def utc_now():
    return datetime.now(UTC)


def answered(record: StreetFacts | None) -> dict[str, str]:
    if record is None:
        return {}
    return {name: getattr(record, name) for name in FACTS if getattr(record, name) != "unknown"}


async def tally(database, property_id, answers: dict[str, str], agrees: bool):
    """Checks of the current answers only, as {fact: count}."""
    if not answers:
        return {}
    rows = await database.execute(
        select(StreetFactCheck.fact, StreetFactCheck.answer, func.count())
        .where(StreetFactCheck.property_id == property_id, StreetFactCheck.agrees.is_(agrees))
        .group_by(StreetFactCheck.fact, StreetFactCheck.answer)
    )
    return {fact: count for fact, answer, count in rows.all() if answers.get(fact) == answer}


async def public_view(database, property_id) -> tuple[dict[str, str], dict[str, int]]:
    """What renters see: the answered questions and how many renters agreed with each."""
    answers = answered(await database.get(StreetFacts, property_id))
    return answers, await tally(database, property_id, answers, True)


async def detail(database, parent: Property, record: StreetFacts | None) -> StreetDetail:
    answers = answered(record)
    return StreetDetail(
        **{name: getattr(record, name) if record else "unknown" for name in FACTS},
        property_id=parent.id,
        version=record.version if record else 0,
        property_version=parent.version,
        can_update=parent.state == "draft",
        agreed=await tally(database, parent.id, answers, True),
        disputed=sorted(await tally(database, parent.id, answers, False)),
    )


async def save(database, parent: Property, user: User, payload) -> StreetDetail:
    record = await database.get(StreetFacts, parent.id, with_for_update=True)
    if (
        parent.state != "draft"
        or payload.expected_property_version != parent.version
        or payload.expected_version != (record.version if record else 0)
    ):
        raise HTTPException(409, CHANGED)
    moment = utc_now()
    if record is None:
        record = StreetFacts(property_id=parent.id, version=1)
        database.add(record)
        changed = list(FACTS)
    else:
        changed = [name for name in FACTS if getattr(record, name) != getattr(payload, name)]
        record.version += 1
    for name in StreetAnswers.model_fields:
        setattr(record, name, getattr(payload, name))
    record.updated_at = parent.updated_at = moment
    # Checks of an answer never carry over to a new answer.
    if changed:
        await database.execute(
            delete(StreetFactCheck).where(
                StreetFactCheck.property_id == parent.id, StreetFactCheck.fact.in_(changed)
            )
        )
    # As for amenities: a monotonic parent version, so old approvals never revive.
    parent.version += 1
    event(database, parent, user, "updated")
    await database.flush()
    return await detail(database, parent, record)


async def attended(database, user: User, viewing_id, lock=False) -> tuple[Viewing, bool]:
    """The renter's own viewing, and whether its check window is open now."""
    from app.services.report import FEEDBACK_WINDOW

    row = await database.get(Viewing, viewing_id, with_for_update=lock)
    if row is None or row.tenant_id != user.id:
        raise HTTPException(404, "This viewing is not available.")
    return row, row.state == "completed" and utc_now() <= row.starts_at + FEEDBACK_WINDOW


async def check_status(database, user: User, row: Viewing, open_: bool, record=None):
    record = record or await database.get(StreetFacts, row.property_id)
    answers = answered(record)
    mine = (
        await database.execute(
            select(StreetFactCheck.fact, StreetFactCheck.answer, StreetFactCheck.agrees).where(
                StreetFactCheck.property_id == row.property_id,
                StreetFactCheck.user_id == user.id,
            )
        )
    ).all()
    given = {fact: agrees for fact, answer, agrees in mine if answers.get(fact) == answer}
    return StreetCheckStatus(
        answers=answers,
        given=given,
        can_give=open_ and any(fact not in given for fact in answers),
    )


async def status(database, user: User, viewing_id) -> StreetCheckStatus:
    row, open_ = await attended(database, user, viewing_id)
    return await check_status(database, user, row, open_)


async def give(database, user: User, viewing_id, payload: StreetCheckInput) -> StreetCheckStatus:
    row, open_ = await attended(database, user, viewing_id, lock=True)
    if not open_:
        raise HTTPException(409, WINDOW_CLOSED)
    # Locking the answers serializes this check with an owner changing them.
    record = await database.get(StreetFacts, row.property_id, with_for_update=True)
    answers = answered(record)
    facts = [verdict.fact for verdict in payload.verdicts]
    if len(set(facts)) != len(facts):
        raise HTTPException(422, "Check each answer once.")
    if any(answers.get(verdict.fact) != verdict.answer for verdict in payload.verdicts):
        raise HTTPException(409, OWNER_CHANGED)
    done = set(
        (
            await database.scalars(
                select(StreetFactCheck.fact).where(
                    StreetFactCheck.property_id == row.property_id,
                    StreetFactCheck.user_id == user.id,
                    StreetFactCheck.fact.in_(facts),
                )
            )
        ).all()
    )
    if done:
        raise HTTPException(409, "You already checked these answers.")
    moment = utc_now()
    for verdict in payload.verdicts:
        database.add(
            StreetFactCheck(
                property_id=row.property_id,
                viewing_id=row.id,
                user_id=user.id,
                fact=verdict.fact,
                answer=verdict.answer,
                agrees=verdict.right,
                created_at=moment,
            )
        )
    await database.flush()
    return await check_status(database, user, row, open_, record)


async def disputed_for_staff(database) -> list[StaffDisputedAnswer]:
    """Recent disagreements with an owner's current answer; never who disagreed."""
    rows = (
        await database.execute(
            select(StreetFactCheck, StreetFacts)
            .join(StreetFacts, StreetFacts.property_id == StreetFactCheck.property_id)
            .where(StreetFactCheck.agrees.is_(False))
            .order_by(StreetFactCheck.created_at.desc(), StreetFactCheck.id)
            .limit(300)
        )
    ).all()
    return [
        StaffDisputedAnswer(
            property_id=check.property_id,
            fact=check.fact,
            answer=check.answer,
            created_at=check.created_at,
        )
        for check, facts in rows
        if getattr(facts, check.fact) == check.answer
    ][:100]
