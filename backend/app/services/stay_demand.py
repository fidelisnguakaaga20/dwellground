"""The optional short-stay question (Stays Stage 0, SRS-A-001, decision 180).

A signed-in ordinary account may give, change or remove one answer. The answer
never affects search, listings, verification or anything else. Administrators see
totals only. Answers are in the person's data download, deleted when the account
is anonymised, and deleted 12 months after they were last changed (retention.py).
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.models.auth import User
from app.models.stay_demand import ANSWERS, StayDemandAnswer
from app.schemas.stay_demand import (
    StayDemandCounts,
    StayDemandInput,
    StayDemandView,
    StayDemandWeek,
)

WEEKS = 12


def utc_now():
    return datetime.now(UTC)


def view(row: StayDemandAnswer | None) -> StayDemandView:
    if row is None:
        return StayDemandView(answer=None, answered_at=None, changed_at=None)
    return StayDemandView(answer=row.answer, answered_at=row.answered_at, changed_at=row.changed_at)


async def mine(database, user: User) -> StayDemandView:
    return view(await database.get(StayDemandAnswer, user.id))


async def answer(database, user: User, payload: StayDemandInput) -> StayDemandView:
    moment = utc_now()
    statement = insert(StayDemandAnswer).values(
        user_id=user.id, answer=payload.answer, answered_at=moment, changed_at=moment
    )
    # Giving the same answer again changes nothing, so it cannot extend retention.
    await database.execute(
        statement.on_conflict_do_update(
            index_elements=[StayDemandAnswer.user_id],
            set_={"answer": statement.excluded.answer, "changed_at": moment},
            where=StayDemandAnswer.answer != statement.excluded.answer,
        )
    )
    row = await database.scalar(
        select(StayDemandAnswer)
        .where(StayDemandAnswer.user_id == user.id)
        .execution_options(populate_existing=True)
    )
    return view(row)


async def remove(database, user: User) -> StayDemandView:
    await database.execute(delete(StayDemandAnswer).where(StayDemandAnswer.user_id == user.id))
    return view(None)


async def counts(database, moment=None) -> StayDemandCounts:
    """Totals per answer and per week; never which account gave which answer."""
    moment = moment or utc_now()
    totals = dict(
        (
            await database.execute(
                select(StayDemandAnswer.answer, func.count()).group_by(StayDemandAnswer.answer)
            )
        ).all()
    )
    week = func.date_trunc("week", func.timezone("UTC", StayDemandAnswer.changed_at))
    start = (moment - timedelta(days=moment.weekday())).date() - timedelta(weeks=WEEKS - 1)
    rows = (
        await database.execute(
            select(week.label("week"), StayDemandAnswer.answer, func.count())
            .where(StayDemandAnswer.changed_at >= datetime.combine(start, datetime.min.time(), UTC))
            .group_by(week, StayDemandAnswer.answer)
        )
    ).all()
    by_week: dict = {}
    for when, given, number in rows:
        by_week.setdefault(when.date(), dict.fromkeys(ANSWERS, 0))[given] = number
    weeks = [
        StayDemandWeek(week_starting=day, **by_week.get(day, dict.fromkeys(ANSWERS, 0)))
        for day in (start + timedelta(weeks=offset) for offset in range(WEEKS))
    ]
    return StayDemandCounts(
        total=sum(totals.values()),
        **{key: totals.get(key, 0) for key in ANSWERS},
        weeks=list(reversed(weeks)),
    )
