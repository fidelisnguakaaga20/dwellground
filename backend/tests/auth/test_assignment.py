import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.permissions import permissions_for
from app.models.assignment import VerificationAssignment, VerificationAssignmentEvent
from app.models.auth import AuthSession, StaffMfa, User, UserRole
from app.models.property import Property
from app.services import assignment, review
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_availability import declare
from tests.auth.test_geography import choose
from tests.auth.test_lifecycle import administrator
from tests.auth.test_listing_details import save_details
from tests.auth.test_mfa import provision
from tests.auth.test_property import ROOT as PROPERTY_ROOT
from tests.auth.test_property import write
from tests.auth.test_rental import save
from tests.auth.test_review import FIELDS, act, prepare_review, read_review
from tests.auth.test_triage import correct

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/verification-assignments"


async def prepare(auth_env, owner, admin, verifier):
    _, parent = await prepare_review(auth_env, owner)
    assert (await act(owner, parent)).status_code == 200
    await administrator(auth_env, admin)
    await administrator(auth_env, verifier, "verifier@example.com", "property_verifier")
    verifier_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
    return parent, verifier_id


async def read(client, parent):
    response = await client.get(f"{ROOT}/{parent}")
    assert response.status_code == 200
    return response.json()


def expected(view):
    return {
        "expected_version": view["version"],
        "expected_review_version": view["review_version"],
        "expected_context": view["context_digest"],
    }


async def assign(admin, parent, verifier_id, view=None, **extra):
    view = view or await read(admin, parent)
    return await post(
        admin,
        f"verification-assignments/{parent}/assign",
        {
            **expected(view),
            "assignee_id": verifier_id,
            "due_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            **extra,
        },
    )


async def respond(verifier, parent, view=None, action="accepted", **extra):
    view = view or await read(verifier, parent)
    return await post(
        verifier,
        f"verification-assignments/{parent}/respond",
        {**expected(view), "action": action, **extra},
    )


async def cancel(admin, parent, view=None):
    view = view or await read(admin, parent)
    return await post(admin, f"verification-assignments/{parent}/cancel", expected(view))


async def test_private_assignment_accept_cancel_decline_and_explicit_reassignment(
    auth_env, monkeypatch
):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        opened = await read(admin, parent)
        assert opened["version"] == 0 and opened["state"] == "unassigned" and opened["can_assign"]
        original_open = Path.open

        def no_media(path, *args, **kwargs):
            assert not any(part in ("photos", "derivatives") for part in path.parts)
            return original_open(path, *args, **kwargs)

        with monkeypatch.context() as guarded:
            guarded.setattr(Path, "open", no_media)
            result = await assign(admin, parent, verifier_id, opened)
            assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
            for private in (
                FIELDS["private_address"],
                "owner@example.com",
                "verifier@example.com",
                "Synthetic Resident",
                "description",
                "photo",
                "file_path",
            ):
                assert private not in result.text
            task = await read(verifier, parent)
            assert (
                task["can_respond"] and not task["can_assign"] and not task["publication_eligible"]
            )
            accepted = await respond(verifier, parent, task)
        assert accepted.status_code == 200 and accepted.json()["state"] == "accepted"
        assert not accepted.json()["can_respond"]
        assert (await respond(verifier, parent, task)).status_code == 409
        assert (await assign(admin, parent, verifier_id)).status_code == 409
        assert (await cancel(admin, parent)).json()["state"] == "cancelled"
        assert (await assign(admin, parent, verifier_id)).json()["version"] == 4
        declined = await respond(verifier, parent, action="declined", reason="capacity")
        assert declined.status_code == 200 and declined.json()["state"] == "declined"
        assert (await assign(admin, parent, verifier_id)).json()["version"] == 6
        assert not (await read_review(owner, parent))["publication_eligible"]
        async with auth_env.engine.connect() as db:
            assert (
                await db.scalar(select(func.count()).select_from(VerificationAssignmentEvent)) == 6
            )


@pytest.mark.parametrize(
    "role", ["tenant", "landlord", "field_reporter", "founder_private", "research_analyst"]
)
async def test_other_roles_cannot_access_staff_assignments(role, auth_env):
    if role == "research_analyst":
        assert not {"verification:assign", "verification:respond"} & permissions_for([role])
        return
    async with auth_env.client() as client:
        if role in {"tenant", "landlord"}:
            from tests.auth.test_property import landlord

            if role == "landlord":
                await landlord(auth_env, client)
            else:
                await login(client, await register(client))
        else:
            await administrator(auth_env, client, role=role)
        assert (await client.get(ROOT)).status_code == 403
        assert (await client.get(ROOT + "/verifiers")).status_code == 403
        assert (await client.get(ROOT + "/" + str(uuid.uuid4()))).status_code == 403


async def test_directory_is_reference_only_excludes_unconfirmed_mixed_suspended_and_self(auth_env):
    async with auth_env.client() as admin, auth_env.client() as verifier:
        await administrator(auth_env, admin)
        await administrator(auth_env, verifier, "verifier@example.com", "property_verifier")
        verifier_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
        await provision(auth_env, email="pending@example.com", role="property_verifier")
        directory = await admin.get(ROOT + "/verifiers", params={"page_size": 1})
        assert directory.status_code == 200 and directory.json()["items"] == [{"id": verifier_id}]
        assert not directory.json()["has_more"] and "no-store" in directory.headers["cache-control"]
        assert "email" not in directory.text and "name" not in directory.text
        async with auth_env.engine.begin() as db:
            await db.execute(
                UserRole.__table__.insert().values(user_id=uuid.UUID(verifier_id), role="tenant")
            )
        assert (await admin.get(ROOT + "/verifiers")).json()["items"] == []
        assert (await verifier.get(ROOT)).status_code == 401
        assert (await admin.get(ROOT, params={"page_size": 101})).status_code == 422
        assert (await admin.get(ROOT + "/verifiers", params={"page": 0})).status_code == 422


async def test_wrong_verifier_staff_role_and_mfa_cannot_read_or_act(auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
        auth_env.client() as other,
        auth_env.client() as guest,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        view = (await assign(admin, parent, verifier_id)).json()
        await administrator(auth_env, other, "other@example.com", "property_verifier")
        for target in (parent, str(uuid.uuid4())):
            assert (await other.get(f"{ROOT}/{target}")).status_code == 404
            assert (await respond(other, target, view)).status_code == 404
        assert (await other.get(ROOT)).json()["items"] == []
        assert (await guest.get(ROOT)).status_code == 401
        assert (await respond(admin, parent, view)).status_code == 403
        assert (await cancel(verifier, parent, view)).status_code == 403
        assert (await verifier.get(ROOT + "/verifiers")).status_code == 403
        assert (
            await assign(admin, parent, (await admin.get("/api/v1/auth/me")).json()["id"], view)
        ).status_code == 404
        assert (await admin.get(f"{PROPERTY_ROOT}/{parent}/photos")).status_code == 403
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(AuthSession)
                .where(AuthSession.user_id == uuid.UUID(verifier_id))
                .values(mfa_authenticated_at=None)
            )
        assert (await respond(verifier, parent, view)).status_code == 401


@pytest.mark.parametrize(
    "change", ["property", "costs", "details", "location", "correction", "expiry"]
)
async def test_changed_context_and_deadlines_block_verifier_responses(
    change, auth_env, monkeypatch
):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        task = (await assign(admin, parent, verifier_id)).json()
        if change == "property":
            assert (
                await write(
                    owner,
                    f"/{parent}",
                    {**FIELDS, "description": "Changed synthetic details", "expected_version": 1},
                )
            ).status_code == 200
        elif change == "costs":
            assert (
                await save(owner, parent, version=1, rent_amount_kobo=300_000_001)
            ).status_code == 200
        elif change == "details":
            assert (await save_details(owner, parent)).status_code == 200
        elif change == "location":
            assert (await choose(owner, parent, None)).status_code == 200
        elif change == "correction":
            assert (await correct(admin, parent)).status_code == 200
        else:
            after = datetime.fromisoformat(task["availability_expires_at"]) + timedelta(seconds=1)
            monkeypatch.setattr(review, "utc_now", lambda: after)
        assert (await respond(verifier, parent, task)).status_code == 409
        current = await read(verifier, parent)
        assert current["effective_state"] == "stale" and not current["can_respond"]
        assert not current["publication_eligible"]
        assert (await cancel(admin, parent)).status_code == 200


async def test_availability_reconfirmation_keeps_the_assignment_bound(auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        task = (await assign(admin, parent, verifier_id)).json()
        assert (await declare(owner, parent, version=1)).status_code == 200
        current = await read(verifier, parent)
        assert current["context_digest"] == task["context_digest"]
        assert current["effective_state"] == "assigned" and current["can_respond"]
        assert (await respond(verifier, parent, task)).status_code == 200


@pytest.mark.parametrize("operation", ["withdraw", "archive", "closure"])
async def test_owner_lifecycle_cancels_atomically_and_resubmission_cannot_revive(
    operation, auth_env
):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        task = (await assign(admin, parent, verifier_id)).json()
        if operation == "withdraw":
            assert (await act(owner, parent, action="withdraw")).status_code == 200
        elif operation == "archive":
            assert (
                await write(owner, f"/{parent}/archive", {"expected_version": 1})
            ).status_code == 200
        else:
            assert (
                await post(
                    owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            ).status_code == 202
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 404
        assert (await respond(verifier, parent, task)).status_code == 404
        assert (await verifier.get(ROOT)).json()["items"] == []
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(VerificationAssignment.state)) == "cancelled"
            assert (
                await db.scalar(select(func.count()).select_from(VerificationAssignmentEvent)) == 2
            )
        if operation == "withdraw":
            assert (await act(owner, parent)).status_code == 200
            current = await read(verifier, parent)
            assert current["state"] == "cancelled" and not current["can_respond"]
            assert current["review_version"] != current["linked_review_version"]
            assert (await respond(verifier, parent, task)).status_code == 409


@pytest.mark.parametrize(
    "operation", ["respond_cancel", "assign_edit", "cancel_archive", "competing_assign"]
)
async def test_concurrent_staff_and_owner_actions_have_serialized_outcomes(operation, auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
        auth_env.client() as second_admin,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        if operation == "competing_assign":
            await administrator(auth_env, second_admin, "second-admin@example.com")
            view = await read(admin, parent)
            results = await asyncio.wait_for(
                asyncio.gather(
                    assign(admin, parent, verifier_id, view),
                    assign(second_admin, parent, verifier_id, view),
                ),
                30,
            )
            assert sorted(r.status_code for r in results) == [200, 409]
        elif operation == "assign_edit":
            view = await read(admin, parent)
            results = await asyncio.wait_for(
                asyncio.gather(
                    assign(admin, parent, verifier_id, view),
                    write(
                        owner,
                        f"/{parent}",
                        {**FIELDS, "description": "Edited synthetic unit", "expected_version": 1},
                    ),
                ),
                30,
            )
            assert results[0].status_code in {200, 409} and results[1].status_code == 200
        else:
            view = (await assign(admin, parent, verifier_id)).json()
            if operation == "respond_cancel":
                results = await asyncio.wait_for(
                    asyncio.gather(respond(verifier, parent, view), cancel(admin, parent, view)), 30
                )
                assert sorted(r.status_code for r in results) == [200, 409]
            else:
                results = await asyncio.wait_for(
                    asyncio.gather(
                        cancel(admin, parent, view),
                        write(owner, f"/{parent}/archive", {"expected_version": 1}),
                    ),
                    30,
                )
                assert results[0].status_code in {200, 404} and results[1].status_code == 200
                async with auth_env.engine.connect() as db:
                    assert await db.scalar(select(VerificationAssignment.state)) == "cancelled"
                    assert (
                        await db.scalar(
                            select(func.count()).select_from(VerificationAssignmentEvent)
                        )
                        == 2
                    )


@pytest.mark.parametrize(
    "extra",
    [
        {"reason": "free text"},
        {"reason": "capacity"},
        {"state": "approved"},
        {"expected_version": True},
        {"expected_review_version": 0},
        {"expected_context": "a"},
    ],
)
async def test_strict_response_inputs_reject_approval_injection(extra, auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        task = (await assign(admin, parent, verifier_id)).json()
        assert (await respond(verifier, parent, task, **extra)).status_code == 422
        assert (await respond(verifier, parent, task, action="declined")).status_code == 422
        assert (await read(verifier, parent))["version"] == 1


async def test_csrf_origin_body_bounds_and_durable_quota(auth_env):
    async with (
        auth_env.client(auth_admin_mutation_limit=1) as admin,
        auth_env.client() as owner,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        view = await read(admin, parent)
        body = {
            **expected(view),
            "assignee_id": verifier_id,
            "due_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }
        path = f"{ROOT}/{parent}/assign"
        assert (await admin.post(path, json=body)).status_code == 403
        token = await csrf(admin)
        assert (
            await admin.post(
                path, json=body, headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"}
            )
        ).status_code == 403
        assert (
            await admin.post(
                path,
                content=b"x" * 16385,
                headers={
                    "X-CSRF-Token": token,
                    "Origin": "http://testserver",
                    "Content-Type": "application/json",
                },
            )
        ).status_code == 413
        assert (await assign(admin, parent, verifier_id, view)).status_code == 200
        cookies = dict(admin.cookies)
    async with auth_env.client(auth_admin_mutation_limit=1) as admin:
        admin.cookies.update(cookies)
        assert (await cancel(admin, parent)).status_code == 429


@pytest.mark.parametrize("operation", ["assign", "respond"])
async def test_deadline_crossing_between_view_and_mutation_is_rechecked(
    operation, auth_env, monkeypatch
):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        if operation == "respond":
            assert (await assign(admin, parent, verifier_id)).status_code == 200
        real = assignment.check_deadline

        def crossing(current, *args, **kwargs):
            monkeypatch.setattr(review, "utc_now", lambda: current.availability_expires_at)
            return real(current, *args, **kwargs)

        monkeypatch.setattr(assignment, "check_deadline", crossing)
        result = (
            await assign(admin, parent, verifier_id)
            if operation == "assign"
            else await respond(verifier, parent)
        )
        assert result.status_code == 409
        async with auth_env.engine.connect() as db:
            assert await db.scalar(
                select(func.count()).select_from(VerificationAssignmentEvent)
            ) == (0 if operation == "assign" else 1)


async def test_event_failure_rolls_back_assign_response_and_parent_archive(auth_env, monkeypatch):
    def one(settings):
        return create_async_engine(
            settings.database_url.get_secret_value(), pool_size=1, max_overflow=0, pool_timeout=0.2
        )

    monkeypatch.setattr("app.main.create_database_engine", one)
    original = assignment.record_event

    def fail(*args):
        raise SQLAlchemyError("synthetic assignment event failure")

    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        monkeypatch.setattr(assignment, "record_event", fail)
        assert (await assign(admin, parent, verifier_id)).status_code == 503
        assert (await read(admin, parent))["version"] == 0
        monkeypatch.setattr(assignment, "record_event", original)
        task = (await assign(admin, parent, verifier_id)).json()
        monkeypatch.setattr(assignment, "record_event", fail)
        assert (await respond(verifier, parent, task)).status_code == 503
        assert (
            await write(owner, f"/{parent}/archive", {"expected_version": 1})
        ).status_code == 503
        assert (await read(admin, parent))["state"] == "assigned"
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(Property.state)) == "draft"
            assert (
                await db.scalar(select(func.count()).select_from(VerificationAssignmentEvent)) == 1
            )


async def test_database_constraints_and_migration_preserve_owner_review(auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        assert (await assign(admin, parent, verifier_id)).status_code == 200
        async with auth_env.engine.begin() as db:
            for values in (
                {"version": 0},
                {"review_version": 999},
                {"state": "passed"},
                {"assigned_by_user_id": uuid.UUID(verifier_id)},
            ):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(update(VerificationAssignment).values(**values))
    await migrate(auth_env.database_url, "downgrade", "0015_structured_location")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(func.count()).select_from(VerificationAssignment)) == 0
        assert await db.scalar(select(Property.version)) == 1


@pytest.mark.parametrize(
    "due", ["2000-01-01T00:00:00+00:00", "2100-01-01T00:00:00+00:00", "2026-10-28T12:00:00"]
)
async def test_due_date_must_be_aware_future_and_within_availability(due, auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        assert (await assign(admin, parent, verifier_id, due_at=due)).status_code == 422
        assert (await read(admin, parent))["version"] == 0


async def test_overdue_assignment_and_unknown_legacy_deadline_cannot_be_accepted(
    auth_env, monkeypatch
):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        task = (await assign(admin, parent, verifier_id)).json()
        original = review.utc_now
        monkeypatch.setattr(review, "utc_now", lambda: datetime.fromisoformat(task["due_at"]))
        assert (await respond(verifier, parent, task)).status_code == 409
        assert (await read(verifier, parent))["effective_state"] == "stale"
        monkeypatch.setattr(review, "utc_now", original)
        admin_cookies, verifier_cookies = dict(admin.cookies), dict(verifier.cookies)
    await migrate(auth_env.database_url, "downgrade", "0016_verification_assignments")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(VerificationAssignment.due_at)) is None
        assert await db.scalar(select(VerificationAssignment.version)) == 1
    async with auth_env.client() as admin, auth_env.client() as verifier:
        admin.cookies.update(admin_cookies)
        verifier.cookies.update(verifier_cookies)
        legacy = await read(verifier, parent)
        assert legacy["due_at"] is None and not legacy["can_respond"]
        assert legacy["effective_state"] == "stale"
        assert (await respond(verifier, parent, task)).status_code == 409
        assert (await cancel(admin, parent)).status_code == 200
        assert (await assign(admin, parent, verifier_id)).status_code == 200


async def test_verifier_mfa_change_while_assignment_waits_is_rechecked_after_lock(auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare(auth_env, owner, admin, verifier)
        view = await read(admin, parent)
        async with auth_env.engine.connect() as blocker:
            transaction = await blocker.begin()
            blocker_id = await blocker.scalar(text("SELECT pg_backend_pid()"))
            await blocker.execute(
                select(User)
                .where(User.id == uuid.UUID(verifier_id))
                .with_for_update(key_share=True)
            )
            pending = asyncio.create_task(assign(admin, parent, verifier_id, view))
            try:

                async def wait_for_waiter():
                    while True:
                        async with auth_env.engine.connect() as observer:
                            waiting = await observer.scalar(
                                text(
                                    "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                                    "WHERE datname=current_database() "
                                    "AND :blocker = ANY(pg_blocking_pids(pid)))"
                                ),
                                {"blocker": blocker_id},
                            )
                        if waiting:
                            return
                        await asyncio.sleep(0.01)

                await asyncio.wait_for(wait_for_waiter(), 2)
                await blocker.execute(
                    update(StaffMfa)
                    .where(StaffMfa.user_id == uuid.UUID(verifier_id))
                    .values(confirmed_at=None)
                )
                await transaction.commit()
                assert (await asyncio.wait_for(pending, 10)).status_code == 404
            finally:
                if transaction.is_active:
                    await transaction.rollback()
                if not pending.done():
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(VerificationAssignment)) == 0


async def test_administrator_cannot_assign_self(auth_env):
    # SRS 41: staff self-assignment is blocked, even by an administrator.
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, _ = await prepare(auth_env, owner, admin, verifier)
        admin_id = (await admin.get("/api/v1/auth/me")).json()["id"]
        response = await assign(admin, parent, admin_id)
        assert response.status_code == 404
        assert response.json() == {"detail": "Eligible verifier not found."}
        assert (await read(admin, parent))["state"] == "unassigned"
        async with auth_env.engine.begin() as db:
            assert await db.scalar(select(func.count()).select_from(VerificationAssignment)) == 0
