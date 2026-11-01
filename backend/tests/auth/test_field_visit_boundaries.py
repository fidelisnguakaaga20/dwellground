import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.field_visit import FieldVisitEvent
from app.services import field_visit
from tests.auth.support import PASSWORD, migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_field_visit import OPTIONS, mutate, propose, read, ready
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_review import act

pytestmark = pytest.mark.integration


async def test_other_authorized_administrator_may_cancel_existing_visit(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
        auth_env.client() as other,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        await administrator(auth_env, other, "different-admin@example.com")
        assert (await cancel(other, parent)).status_code == 200
        assert (await read(owner, parent, True))["state"] == "cancelled"
        async with AsyncSession(auth_env.engine) as db:
            assert await field_visit.recovery_findings(db) == 0


async def test_failed_assignment_cancellation_rolls_back_visit_and_withdrawal(
    auth_env, monkeypatch
):
    from app.services import assignment

    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        assert (
            await mutate(owner, parent, await read(owner, parent, True), True, action="consented")
        ).status_code == 200

        def fail(*args, **kwargs):
            raise SQLAlchemyError("Synthetic assignment event failure")

        with monkeypatch.context() as failure:
            failure.setattr(assignment, "record_event", fail)
            assert (await act(owner, parent, action="withdraw")).status_code == 503
        assert (await read(owner, parent, True))["state"] == "consented"
        assert (await owner.get(f"/api/v1/landlord/properties/{parent}/review")).json()[
            "effective_state"
        ] == "submitted"
        async with AsyncSession(auth_env.engine) as db:
            assert await db.scalar(select(func.count()).select_from(FieldVisitEvent)) == 2
            assert await field_visit.recovery_findings(db) == 0


async def test_downgrade_refuses_retained_visit_history(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        with pytest.raises(RuntimeError, match="Refusing to discard retained visit history"):
            await migrate(auth_env.database_url, "downgrade", "0024_evidence_access")
        assert (await read(owner, parent, True))["state"] == "proposed"


async def test_actual_closure_cancels_but_retains_consent_history(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        assert (
            await mutate(owner, parent, await read(owner, parent, True), True, action="consented")
        ).status_code == 200
        assert (
            await post(owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 202
        assert (
            await owner.get(f"/api/v1/landlord/properties/{parent}/field-visit")
        ).status_code == 401
        async with AsyncSession(auth_env.engine) as db:
            actions = (
                await db.scalars(select(FieldVisitEvent.action).order_by(FieldVisitEvent.version))
            ).all()
            assert actions == ["proposed", "consented", "cancelled"]
            assert await field_visit.recovery_findings(db) == 0


async def test_cancellation_survives_quota_exhaustion_and_disabled_switch(auth_env):
    async with (
        auth_env.client(**OPTIONS, property_write_limit=1) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        # Owner property preparation needs its ordinary write quota; restrict only visit writes.
        runtime(owner)[1].property_write_limit = 60
        parent = await ready(auth_env, owner, admin, verifier)
        runtime(owner)[1].property_write_limit = 1
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        result = await mutate(owner, parent, view, True, action="consented")
        assert result.status_code == 200
        assert (
            await mutate(owner, parent, result.json(), True, action="declined")
        ).status_code == 429
        runtime(owner)[1].field_visits_synthetic = False
        current = await read(owner, parent, True)
        assert not current["synthetic_mode"] and current["can_cancel"]
        assert (await mutate(owner, parent, current, True, action="cancelled")).json()[
            "state"
        ] == "cancelled"


async def test_late_commit_is_uncertain_not_a_false_success(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        view = await read(owner, parent, True)
        original = field_visit.append

        async def mark(database, *args, **kwargs):
            record = await original(database, *args, **kwargs)
            database.info["visit_commit_delay"] = record.starts_at
            return record

        def delay(session):
            if (deadline := session.info.get("visit_commit_delay")) is not None:
                monkeypatch.setattr(field_visit, "utc_now", lambda: deadline)

        monkeypatch.setattr(field_visit, "append", mark)
        event.listen(Session, "after_commit", delay)
        try:
            result = await mutate(owner, parent, view, True, action="consented")
        finally:
            event.remove(Session, "after_commit", delay)
        assert result.status_code == 409 and "may have been recorded" in result.text
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(FieldVisitEvent)) == 2
        current = await read(owner, parent, True)
        assert current["state"] == "consented" and not current["can_consent"]


async def test_capacity_reserves_a_terminal_cancellation(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client() as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert (await propose(verifier, parent)).status_code == 200
        # Fill retained synthetic history directly, without hundreds of API mutations.
        from app.models.field_visit import FieldVisitSchedule

        async with AsyncSession(auth_env.engine) as db, db.begin():
            head = (await db.scalars(select(FieldVisitSchedule))).one()
            previous = await field_visit.history(db, head)
            snapshot = {key: getattr(previous, key) for key in field_visit.SNAPSHOT}
            for _ in range(254):
                await field_visit.append(
                    db, head.property_id, head, previous, previous.verifier_id, "proposed", snapshot
                )
        assert not (await read(verifier, parent))["can_propose"]
        current = await read(owner, parent, True)
        assert current["version"] == 255 and current["can_cancel"] and not current["can_consent"]
        assert (await mutate(owner, parent, current, True, action="cancelled")).json()[
            "version"
        ] == 256
        async with AsyncSession(auth_env.engine) as db:
            assert await field_visit.recovery_findings(db) == 0
