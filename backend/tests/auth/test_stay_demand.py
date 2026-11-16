"""Stays Stage 0: the optional short-stay question (SRS-A-001, decision 180)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.auth import User
from app.models.stay_demand import StayDemandAnswer
from app.services import retention
from tests.auth.support import PASSWORD, csrf, migrate, post
from tests.auth.test_area_work import tenant_session
from tests.auth.test_lifecycle import administrator
from tests.auth.test_privacy import age_closure, close

pytestmark = pytest.mark.integration
OWN = "/api/v1/auth/stay-demand"
COUNTS = "/api/v1/auth/moderation/stay-demand"


def factory(auth_env):
    return async_sessionmaker(auth_env.engine, expire_on_commit=False)


async def give(client, answer, **extra):
    return await post(client, "stay-demand", {"answer": answer, **extra})


async def user_id(auth_env, email):
    async with auth_env.engine.connect() as db:
        return await db.scalar(select(User.id).where(User.email == email))


async def age_answer(auth_env, email, days):
    moment = datetime.now(UTC) - timedelta(days=days)
    async with auth_env.engine.begin() as db:
        await db.execute(
            update(StayDemandAnswer)
            .where(StayDemandAnswer.user_id == await user_id(auth_env, email))
            .values(answered_at=moment, changed_at=moment)
        )


async def test_own_answer_can_be_given_changed_and_removed(auth_env):
    async with auth_env.client() as person, auth_env.client() as guest:
        await tenant_session(auth_env, person)
        empty = {"answer": None, "answered_at": None, "changed_at": None}
        assert (await person.get(OWN)).json() == empty
        first = await give(person, "need_now")
        assert first.status_code == 200, first.text
        assert first.json()["answer"] == "need_now"
        # The same answer again changes nothing, so it cannot extend retention.
        again = (await give(person, "need_now")).json()
        assert again == first.json()
        changed = (await give(person, "no")).json()
        assert changed["answer"] == "no"
        assert changed["answered_at"] == first.json()["answered_at"]
        assert changed["changed_at"] >= first.json()["changed_at"]
        assert (await person.get(OWN)).json() == changed
        for bad in ({"answer": "maybe"}, {"answer": "no", "user_id": "x"}, {}):
            assert (await post(person, "stay-demand", bad)).status_code == 422
        refused = await person.post(OWN, json={"answer": "no"}, headers={"X-CSRF-Token": "wrong"})
        assert refused.status_code == 403
        removed = await post(person, "stay-demand/remove", {})
        assert removed.status_code == 200 and removed.json() == empty
        assert (await person.get(OWN)).json() == empty
        assert (await guest.get(OWN)).status_code == 401
        token = await csrf(guest)
        anonymous = await guest.post(OWN, json={"answer": "no"}, headers={"X-CSRF-Token": token})
        assert anonymous.status_code == 401


async def test_staff_cannot_answer_and_see_only_totals(auth_env):
    async with (
        auth_env.client() as first,
        auth_env.client() as second,
        auth_env.client() as admin,
    ):
        await tenant_session(auth_env, first, "first@example.com")
        await tenant_session(auth_env, second, "second@example.com")
        await administrator(auth_env, admin)
        assert (await give(admin, "no")).status_code == 403
        assert (await admin.get(OWN)).status_code == 403
        assert (await give(first, "need_now")).status_code == 200
        assert (await give(second, "needed")).status_code == 200
        assert (await first.get(COUNTS)).status_code == 403
        result = await admin.get(COUNTS)
        assert result.status_code == 200, result.text
        body = result.json()
        assert (body["total"], body["need_now"], body["needed"], body["no"]) == (2, 1, 1, 0)
        assert len(body["weeks"]) == 12
        this_week = body["weeks"][0]
        assert (this_week["need_now"], this_week["needed"]) == (1, 1)
        assert sum(week["need_now"] + week["needed"] for week in body["weeks"]) == 2
        text = json.dumps(body)
        for email in ("first@example.com", "second@example.com"):
            assert email not in text and str(await user_id(auth_env, email)) not in text
        # An answer older than the twelve weeks still counts in the totals.
        await age_answer(auth_env, "second@example.com", 120)
        body = (await admin.get(COUNTS)).json()
        assert body["total"] == 2
        assert sum(week["needed"] for week in body["weeks"]) == 0


async def test_answer_is_downloaded_and_deleted_on_anonymisation(auth_env):
    async with auth_env.client() as person:
        await tenant_session(auth_env, person, "leaver@example.com")
        assert (await give(person, "needed")).status_code == 200
        download = await post(person, "privacy/export", {"password": PASSWORD})
        assert download.status_code == 200, download.text
        section = json.loads(download.content)["short_stay_question"]
        assert section["answer"] == "needed" and section["changed_at"]
        await close(person)
    leaver = await age_closure(auth_env, "leaver@example.com", 31)
    assert await retention.anonymise_due(factory(auth_env)) == 1
    async with auth_env.engine.connect() as db:
        left = select(func.count()).where(StayDemandAnswer.user_id == leaver)
        assert await db.scalar(left) == 0


async def test_answers_are_deleted_twelve_months_after_the_last_change(auth_env):
    async with auth_env.client() as old, auth_env.client() as recent:
        await tenant_session(auth_env, old, "old@example.com")
        await tenant_session(auth_env, recent, "recent@example.com")
        assert (await give(old, "no")).status_code == 200
        assert (await give(recent, "need_now")).status_code == 200
    await age_answer(auth_env, "old@example.com", 400)
    await age_answer(auth_env, "recent@example.com", 300)
    async with factory(auth_env)() as database:
        assert (await retention.due(database))["stay_answers"] == 1
    assert await retention.prune_stay_answers(factory(auth_env)) == 1
    assert await retention.prune_stay_answers(factory(auth_env)) == 0
    async with auth_env.engine.connect() as db:
        left = (await db.scalars(select(StayDemandAnswer.user_id))).all()
        assert left == [await user_id(auth_env, "recent@example.com")]
        assert await db.scalar(select(func.count()).select_from(StayDemandAnswer)) == 1
    categories = [key for key, *_ in retention.SCHEDULE]
    assert "stay_question" in categories


async def test_answer_writes_are_rate_limited(auth_env):
    async with auth_env.client(stay_demand_write_limit=2) as person:
        await tenant_session(auth_env, person)
        assert (await give(person, "no")).status_code == 200
        assert (await post(person, "stay-demand/remove", {})).status_code == 200
        assert (await give(person, "no")).status_code == 429


async def test_migration_round_trip_drift_and_refusal_while_answers_exist(auth_env):
    await migrate(auth_env.database_url, "downgrade", "0045_public_listing_index")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.client() as person:
        await tenant_session(auth_env, person)
        assert (await give(person, "private")).status_code == 200
    with pytest.raises(RuntimeError, match="Refusing to delete"):
        await migrate(auth_env.database_url, "downgrade", "0045_public_listing_index")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(func.count()).select_from(StayDemandAnswer)) == 1
