import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assignment import VerificationAssignmentEvent
from app.models.field_visit import FieldVisitEvent, FieldVisitSchedule
from app.services import field_visit
from tests.auth.support import csrf
from tests.auth.test_assignment import assign, cancel, prepare, respond
from tests.auth.test_property import write
from tests.auth.test_review import act

pytestmark = pytest.mark.integration
OPTIONS = {"field_visits_synthetic": True}


def path(parent, owner=False):
    return (
        f"/api/v1/landlord/properties/{parent}/field-visit"
        if owner
        else f"/api/v1/auth/field-visits/{parent}"
    )


async def read(client, parent, owner=False):
    response = await client.get(path(parent, owner))
    assert response.status_code == 200
    return response.json()


def expected(view):
    return {
        "expected_version": view["version"],
        "expected_assignment_version": view["assignment_version"],
        "expected_review_version": view["review_version"],
        "expected_context": view["context_digest"],
    }


async def mutate(client, parent, view, owner=False, **extra):
    return await client.post(
        path(parent, owner),
        json={**expected(view), **extra},
        headers={"X-CSRF-Token": await csrf(client)},
    )


async def propose(verifier, parent, view=None, **extra):
    view = view or await read(verifier, parent)
    return await mutate(
        verifier,
        parent,
        view,
        starts_at=(datetime.now(UTC) + timedelta(minutes=10)).isoformat(),
        ends_at=(datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
        **extra,
    )


async def ready(auth_env, owner, admin, verifier, accept=True):
    parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
    assert (await assign(admin, parent, verifier_id)).status_code == 200
    if accept:
        assert (await respond(verifier, parent)).status_code == 200
    return parent


async def test_exact_consent_rescheduling_decline_and_cancellation(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        assert view["can_consent"] and view["state"] == "proposed"
        for private in (
            "owner@example.com",
            "verifier_id",
            "owner_id",
            "actor_id",
            "private_address",
            "evidence",
            "phone",
        ):
            assert private not in str(view)
        assert (await mutate(owner, parent, view, True, action="consented")).json()[
            "state"
        ] == "consented"
        assert (await mutate(owner, parent, view, True, action="consented")).status_code == 409
        assert (await propose(verifier, parent)).json()["state"] == "proposed"
        view = await read(owner, parent, True)
        assert (await mutate(owner, parent, view, True, action="declined")).json()[
            "state"
        ] == "declined"
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        consented = await mutate(owner, parent, view, True, action="consented")
        assert consented.status_code == 200
        assert (
            not consented.json()["visit_completed"] and not consented.json()["publication_eligible"]
        )
        assert (await mutate(owner, parent, consented.json(), True, action="cancelled")).json()[
            "state"
        ] == "cancelled"
        async with AsyncSession(auth_env.engine) as db:
            assert await field_visit.recovery_findings(db) == 0
            assert (
                await db.scalars(select(FieldVisitEvent.action).order_by(FieldVisitEvent.version))
            ).all() == [
                "proposed",
                "consented",
                "proposed",
                "declined",
                "proposed",
                "consented",
                "cancelled",
            ]


async def test_default_mode_and_role_boundaries(auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
        auth_env.client() as anonymous,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        view = await read(verifier, parent)
        assert not view["synthetic_mode"] and not view["can_propose"]
        assert (await propose(verifier, parent, view)).status_code == 503
        assert (await anonymous.get(path(parent))).status_code == 401
        assert (await admin.get(path(parent))).status_code == 403
        assert (await owner.get(path(parent))).status_code == 403
        assert (await verifier.get(path(parent, True))).status_code == 403
        assert (await owner.get(path(uuid.uuid4(), True))).status_code == 404


async def test_acceptance_and_csrf_required(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier, accept=False)
        assert (await propose(verifier, parent)).status_code == 409
        assert (await respond(verifier, parent)).status_code == 200
        view = await read(verifier, parent)
        assert (
            await verifier.post(
                path(parent),
                json={
                    **expected(view),
                    "starts_at": (datetime.now(UTC) + timedelta(minutes=10)).isoformat(),
                    "ends_at": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
                },
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 403


@pytest.mark.parametrize("start,end", [(0, 30), (-10, 30), (30, 20), (30, 30), (10, 180), (60, 90)])
async def test_bounded_future_windows(auth_env, start, end):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        now = datetime.now(UTC)
        result = await mutate(
            verifier,
            parent,
            await read(verifier, parent),
            starts_at=(now + timedelta(minutes=start)).isoformat(),
            ends_at=(now + timedelta(minutes=end)).isoformat(),
        )
        assert result.status_code == 422


async def test_extreme_window_dates_are_rejected_without_overflow(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        result = await mutate(
            verifier,
            parent,
            await read(verifier, parent),
            starts_at="9999-12-31T23:00:00Z",
            ends_at="9999-12-31T23:30:00Z",
        )
        assert result.status_code == 422
        assert (await read(verifier, parent))["version"] == 0


async def test_owner_race_has_only_one_decision(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        headers = {"X-CSRF-Token": await csrf(owner)}
        results = await asyncio.wait_for(
            asyncio.gather(
                *[
                    owner.post(
                        path(parent, True),
                        json={**expected(view), "action": action},
                        headers=headers,
                    )
                    for action in ("consented", "declined")
                ]
            ),
            30,
        )
        assert sorted(item.status_code for item in results) == [200, 409]
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(FieldVisitEvent)) == 2


@pytest.mark.parametrize("action", ["withdraw", "cancel", "archive"])
async def test_lifecycle_cancels_transactionally_without_erasing_history(auth_env, action):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        assert (await mutate(owner, parent, view, True, action="consented")).status_code == 200
        if action == "withdraw":
            result = await act(owner, parent, action="withdraw")
        elif action == "cancel":
            result = await cancel(admin, parent)
        else:
            prop = (await owner.get(f"/api/v1/landlord/properties/{parent}")).json()
            result = await write(owner, f"/{parent}/archive", {"expected_version": prop["version"]})
        assert result.status_code == 200
        assert (await read(owner, parent, True))["state"] == "cancelled"
        async with AsyncSession(auth_env.engine) as db:
            assert await field_visit.recovery_findings(db) == 0
            assert await db.scalar(select(func.count()).select_from(FieldVisitEvent)) == 3


async def test_material_edit_cannot_revive_consent_after_revert(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        assert (await mutate(owner, parent, view, True, action="consented")).status_code == 200
        prop = (await owner.get(f"/api/v1/landlord/properties/{parent}")).json()
        for label in ("Changed synthetic unit", prop["label"]):
            result = await write(
                owner, f"/{parent}", {"expected_version": prop["version"], "label": label}
            )
            assert result.status_code == 200
            prop = result.json()
        current = await read(owner, parent, True)
        assert current["effective_state"] == "stale" and not current["can_consent"]
        assert (await mutate(owner, parent, current, True, action="consented")).status_code == 409


@pytest.mark.parametrize("change", ["event", "source"])
async def test_changed_history_fails_closed(auth_env, change):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            if change == "event":
                await db.execute(update(FieldVisitEvent).values(digest="0" * 64))
            else:
                await db.execute(
                    update(VerificationAssignmentEvent)
                    .where(VerificationAssignmentEvent.action == "accepted")
                    .values(context_digest="0" * 64)
                )
        assert (await owner.get(path(parent, True))).status_code == 503
        async with AsyncSession(auth_env.engine) as db:
            assert await field_visit.recovery_findings(db) == 1


async def test_database_failure_rolls_back_proposal_and_head(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        original = field_visit.append

        async def fail(*args, **kwargs):
            await original(*args, **kwargs)
            raise SQLAlchemyError("Synthetic failure")

        monkeypatch.setattr(field_visit, "append", fail)
        assert (await propose(verifier, parent)).status_code == 503
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(FieldVisitSchedule)) == 0
            assert await db.scalar(select(func.count()).select_from(FieldVisitEvent)) == 0


async def test_deadline_crossed_during_write_rolls_back_consent(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        original = field_visit.append

        async def delay(*args, **kwargs):
            event = await original(*args, **kwargs)
            monkeypatch.setattr(field_visit, "utc_now", lambda: event.starts_at)
            return event

        monkeypatch.setattr(field_visit, "append", delay)
        assert (await mutate(owner, parent, view, True, action="consented")).status_code == 409
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(FieldVisitEvent)) == 1


@pytest.mark.parametrize("deadline", ["starts_at", "ends_at"])
async def test_deadlines_enforced_on_reads_without_jobs(auth_env, monkeypatch, deadline):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        monkeypatch.setattr(field_visit, "utc_now", lambda: datetime.fromisoformat(view[deadline]))
        expired = await read(owner, parent, True)
        assert expired["effective_state"] == "expired" and not expired["can_consent"]
        assert (await mutate(owner, parent, expired, True, action="consented")).status_code == 409
