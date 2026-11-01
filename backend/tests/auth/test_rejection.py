import asyncio
import uuid
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.models.assignment import VerificationAssignment, VerificationAssignmentEvent
from app.models.auth import AuthSession, User, UserRole
from app.models.property import Property
from app.models.rejection import ReviewRejection
from app.models.review import ReviewEvent
from app.services import rejection, review
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_assignment import assign, respond
from tests.auth.test_assignment import prepare as prepare_assignment
from tests.auth.test_availability import declare
from tests.auth.test_lifecycle import administrator
from tests.auth.test_listing_details import save_details
from tests.auth.test_photo import upload
from tests.auth.test_property import landlord, write
from tests.auth.test_rental import save
from tests.auth.test_review import FIELDS, act, read_review
from tests.auth.test_triage import ROOT, correct, prepare, read
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration


async def reject(admin, parent, view=None, **extra):
    view = view or await read(admin, parent)
    return await post(
        admin,
        f"admin/listing-reviews/{parent}/reject",
        {
            "expected_version": view["review_version"],
            "expected_context": view["context_digest"],
            "reason": "capacity",
            **extra,
        },
    )


@pytest.mark.parametrize("reason", ["capacity", "unsupported_request", "duplicate_request"])
async def test_rejection_is_private_versioned_retained_and_requires_explicit_resubmission(
    reason, auth_env, monkeypatch
):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        current = await read(admin, parent)
        original_open = Path.open

        def no_media(path, *args, **kwargs):
            assert not any(part in ("photos", "derivatives") for part in path.parts)
            return original_open(path, *args, **kwargs)

        with monkeypatch.context() as guard:
            guard.setattr(Path, "open", no_media)
            result = await reject(admin, parent, current, reason=reason)
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        summary = result.json()
        assert summary["source_version"] == 1 and summary["decision_version"] == 2
        assert summary["reason"]["code"] == reason and summary["is_current_request"]
        for hidden in (
            FIELDS["private_address"],
            "owner@example.com",
            "admin@example.com",
            "actor_user_id",
            "context_digest",
            "photo",
        ):
            assert hidden not in result.text
        assert (await admin.get(f"{ROOT}/{parent}")).status_code == 404
        assert (await reject(admin, parent, current)).status_code == 404
        assert (await admin.get(ROOT)).json()["items"] == []
        owner_view = await read_review(owner, parent)
        assert owner_view["state"] == owner_view["effective_state"] == "rejected"
        assert owner_view["reason"] == "rejected" and owner_view["can_submit"]
        assert not owner_view["can_withdraw"] and not owner_view["publication_eligible"]
        assert owner_view["rejection"] == summary
        assert (await act(owner, parent, action="withdraw")).status_code == 409
        new = (await act(owner, parent, owner_view)).json()
        assert new["version"] == 3 and new["effective_state"] == "submitted"
        assert not new["rejection"]["is_current_request"]
        assert (await reject(admin, parent, current)).status_code == 409
        assert (await reject(admin, parent)).json()["decision_version"] == 4
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ReviewRejection)) == 2
            assert list(
                (
                    await db.execute(select(ReviewEvent.action).order_by(ReviewEvent.version))
                ).scalars()
            ) == ["submitted", "rejected", "submitted", "rejected"]


async def test_rejection_cancels_accepted_assignment_and_cannot_revive_it(auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare_assignment(auth_env, owner, admin, verifier)
        task = (await assign(admin, parent, verifier_id)).json()
        assert (await respond(verifier, parent, task)).status_code == 200
        assert (await reject(admin, parent)).status_code == 200
        assert (
            await verifier.get(f"/api/v1/auth/verification-assignments/{parent}")
        ).status_code == 404
        assert (await act(owner, parent)).status_code == 200
        new = (await admin.get(f"/api/v1/auth/verification-assignments/{parent}")).json()
        assert new["state"] == "cancelled" and new["version"] == 3 and new["can_assign"]
        assert (await respond(verifier, parent, task)).status_code == 409
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(VerificationAssignment.state)) == "cancelled"
            assert (
                await db.scalar(
                    select(VerificationAssignmentEvent.reason).where(
                        VerificationAssignmentEvent.version == 3
                    )
                )
                == "review_rejected"
            )


@pytest.mark.parametrize(
    "role", ["tenant", "landlord", "field_reporter", "property_verifier", "founder_private"]
)
async def test_rejection_does_not_expand_roles(role, auth_env):
    async with auth_env.client() as client:
        target = str(uuid.uuid4())
        view = {"review_version": 1, "context_digest": "0" * 64}
        assert (await reject(client, target, view)).status_code == 401
        if role == "landlord":
            await landlord(auth_env, client)
        elif role == "tenant":
            await login(client, await register(client))
        else:
            await administrator(auth_env, client, role=role)
        assert (await reject(client, target, view)).status_code == 403


@pytest.mark.parametrize(
    "operation", ["withdraw", "archive", "closure", "suspend", "mixed_staff", "self", "correction"]
)
async def test_ineligible_or_already_handled_request_cannot_be_rejected(operation, auth_env):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        current = await read(admin, parent)
        if operation == "withdraw":
            assert (await act(owner, parent, action="withdraw")).status_code == 200
        elif operation == "archive":
            assert (
                await write(owner, f"/{parent}/archive", {"expected_version": 1})
            ).status_code == 200
        elif operation == "closure":
            assert (
                await post(
                    owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            ).status_code == 202
        elif operation == "correction":
            assert (await correct(admin, parent, current)).status_code == 200
        else:
            async with auth_env.engine.begin() as db:
                owner_id = await db.scalar(select(Property.owner_id))
                if operation == "suspend":
                    await db.execute(
                        update(User).where(User.id == owner_id).values(status="suspended")
                    )
                elif operation == "mixed_staff":
                    await db.execute(
                        UserRole.__table__.insert().values(user_id=owner_id, role="founder_private")
                    )
                else:
                    admin_id = await db.scalar(
                        select(User.id).where(User.email == "admin@example.com")
                    )
                    await db.execute(update(Property).values(owner_id=admin_id))
        assert (await reject(admin, parent, current)).status_code == (
            409 if operation == "correction" else 404
        )
        assert (await reject(admin, str(uuid.uuid4()), current)).status_code == 404
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ReviewRejection)) == 0


async def test_rejection_security_strict_schema_and_mfa(auth_env):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        current = await read(admin, parent)
        body = {
            "expected_version": 1,
            "expected_context": current["context_digest"],
            "reason": "capacity",
        }
        path = f"{ROOT}/{parent}/reject"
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
                headers={"X-CSRF-Token": token, "Content-Type": "application/json"},
            )
        ).status_code == 413
        for extra in (
            {"reason": "fraud"},
            {"reason": None},
            {"reason": ["capacity"]},
            {"note": "Private text"},
            {"expected_version": True},
            {"expected_context": "bad"},
            {"state": "approved"},
            {"actor_user_id": str(uuid.uuid4())},
        ):
            assert (await reject(admin, parent, current, **extra)).status_code == 422
        async with auth_env.engine.begin() as db:
            admin_id = await db.scalar(select(User.id).where(User.email == "admin@example.com"))
            await db.execute(
                update(AuthSession)
                .where(AuthSession.user_id == admin_id)
                .values(mfa_authenticated_at=None)
            )
        assert (await reject(admin, parent, current)).status_code == 401


@pytest.mark.parametrize(
    "change", ["property", "costs", "availability", "details", "photo", "expiry"]
)
async def test_changed_and_expired_submissions_cannot_be_rejected(change, auth_env, monkeypatch):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        current = await read(admin, parent)
        if change == "property":
            assert (
                await write(
                    owner, f"/{parent}", {**FIELDS, "expected_version": 1, "label": "Changed unit"}
                )
            ).status_code == 200
        elif change == "costs":
            assert (await save(owner, parent, 1, rent_amount_kobo=1)).status_code == 200
        elif change == "availability":
            assert (await declare(owner, parent, "rented", 1)).status_code == 200
        elif change == "details":
            assert (await save_details(owner, parent)).status_code == 200
        elif change == "photo":
            assert (await upload(owner, parent)).status_code == 200
        else:
            monkeypatch.setattr(
                review,
                "utc_now",
                lambda: datetime.fromisoformat(current["availability_expires_at"]),
            )
        assert not (await read(admin, parent))["can_reject"]
        assert (await reject(admin, parent, current)).status_code == 409


async def test_rejected_remains_handled_through_edit_expiry_and_archive(auth_env, monkeypatch):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        current = await read(admin, parent)
        assert (await reject(admin, parent, current)).status_code == 200
        assert (
            await write(
                owner, f"/{parent}", {**FIELDS, "expected_version": 1, "label": "Changed unit"}
            )
        ).status_code == 200
        monkeypatch.setattr(
            review, "utc_now", lambda: datetime.fromisoformat(current["availability_expires_at"])
        )
        result = await read_review(owner, parent)
        assert result["effective_state"] == "rejected" and result["rejection"]["is_current_request"]
        assert not result["can_submit"]
        assert (await act(owner, parent)).status_code == 409
        assert (
            await write(owner, f"/{parent}/archive", {"expected_version": 2})
        ).status_code == 200
        archived = await read_review(owner, parent)
        assert archived["effective_state"] == "archived" and archived["rejection"]


@pytest.mark.parametrize("crossing_at", ["before_read", "after_read"])
async def test_final_deadline_is_rechecked_before_rejection(crossing_at, auth_env, monkeypatch):
    real = rejection.reject

    async def crossing(database, actor, current, reason):
        if crossing_at == "before_read":
            monkeypatch.setattr(review, "utc_now", lambda: current.availability_expires_at)
        else:
            original_get = database.get

            async def read_then_expire(*args, **kwargs):
                record = await original_get(*args, **kwargs)
                monkeypatch.setattr(review, "utc_now", lambda: current.availability_expires_at)
                return record

            monkeypatch.setattr(database, "get", read_then_expire)
        return await real(database, actor, current, reason)

    monkeypatch.setattr(rejection, "reject", crossing)
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        assert (await reject(admin, parent)).status_code == 409
        assert (await read_review(owner, parent))["version"] == 1


@pytest.mark.parametrize(
    "other", ["rejection", "correction", "withdraw", "archive", "closure", "edit", "accept"]
)
async def test_competing_actions_preserve_decision_and_cancel_assignment(other, auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
        auth_env.client() as second,
    ):
        parent, verifier_id = await prepare_assignment(auth_env, owner, admin, verifier)
        task = (await assign(admin, parent, verifier_id)).json()
        current = await read(admin, parent)
        owner_view = await read_review(owner, parent)
        if other in {"rejection", "correction"}:
            await administrator(auth_env, second, email="second-admin@example.com")

        async def competing():
            if other == "rejection":
                return await reject(second, parent, current)
            if other == "correction":
                return await correct(second, parent, current)
            if other == "accept":
                return await respond(verifier, parent, task)
            if other == "withdraw":
                return await act(owner, parent, owner_view, "withdraw")
            if other == "archive":
                return await write(owner, f"/{parent}/archive", {"expected_version": 1})
            if other == "closure":
                return await post(
                    owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            return await write(
                owner, f"/{parent}", {**FIELDS, "expected_version": 1, "label": "Changed unit"}
            )

        first, second_result = await asyncio.wait_for(
            asyncio.gather(reject(admin, parent, current), competing()), 30
        )
        assert first.status_code in {200, 404, 409}
        assert second_result.status_code in {200, 202, 404, 409}
        if other in {"rejection", "correction"}:
            assert sum(item.status_code == 200 for item in (first, second_result)) == 1
        async with auth_env.engine.connect() as db:
            count = await db.scalar(select(func.count()).select_from(ReviewRejection))
            assert count <= 1
            if count:
                assert await db.scalar(select(VerificationAssignment.state)) == "cancelled"
                assert await db.scalar(select(ReviewRejection.source_version)) == 1
                assert await db.scalar(select(ReviewRejection.decision_version)) == 2


async def test_failed_receipt_rolls_back_decision_event_and_assignment_on_single_connection(
    auth_env, monkeypatch
):
    def one(settings):
        return create_async_engine(
            settings.database_url.get_secret_value(), pool_size=1, max_overflow=0, pool_timeout=0.2
        )

    monkeypatch.setattr("app.main.create_database_engine", one)
    original = rejection.latest

    async def failed(*args):
        raise SQLAlchemyError("Synthetic failure after flushed cancellation")

    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        parent, verifier_id = await prepare_assignment(auth_env, owner, admin, verifier)
        task = (await assign(admin, parent, verifier_id)).json()
        current = await read(admin, parent)
        monkeypatch.setattr(rejection, "latest", failed)
        assert (await reject(admin, parent, current)).status_code == 503
        monkeypatch.setattr(rejection, "latest", original)
        assert (await read_review(owner, parent))["version"] == 1
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ReviewRejection)) == 0
            assert await db.scalar(select(func.count()).select_from(ReviewEvent)) == 1
            assert await db.scalar(select(VerificationAssignment.version)) == task["version"]
            assert await db.scalar(select(VerificationAssignment.state)) == "assigned"
        assert (await reject(admin, parent, current)).status_code == 200


async def test_quota_shared_with_corrections_and_persists_across_clients(auth_env):
    async with auth_env.client() as owner, auth_env.client(auth_admin_mutation_limit=1) as admin:
        _, parent = await prepare(auth_env, owner, admin)
        current = await read(admin, parent)
        assert (await correct(admin, parent, current)).status_code == 200
        cookies = dict(admin.cookies)
    async with auth_env.client(auth_admin_mutation_limit=1) as admin:
        admin.cookies.update(cookies)
        assert (await reject(admin, parent, current)).status_code == 429


async def test_rejection_constraints_and_guarded_migration_keep_handled_history(auth_env):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        assert (await reject(admin, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            for values in (
                {"source_version": 0},
                {"decision_version": 99},
                {"reason": "approved"},
                {"context_digest": "x" * 64},
            ):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(update(ReviewRejection).values(**values))
        with pytest.raises(RuntimeError, match="Refusing downgrade"):
            await migrate(auth_env.database_url, "downgrade", "0017_assignment_deadlines")
        await migrate(auth_env.database_url, "check")
        assert (await read_review(owner, parent))["state"] == "rejected"
        assert (await act(owner, parent)).status_code == 200
        # Even after resubmission, historical rejection must not be erased by rollback.
        with pytest.raises(RuntimeError, match="Refusing downgrade"):
            await migrate(auth_env.database_url, "downgrade", "0017_assignment_deadlines")


async def test_empty_rejection_migration_preserves_existing_submission(auth_env):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        before = await read_review(owner, parent)
        await migrate(auth_env.database_url, "downgrade", "0017_assignment_deadlines")
        await migrate(auth_env.database_url, "upgrade", "head")
        await migrate(auth_env.database_url, "check")
        after = await read_review(owner, parent)
        assert after["version"] == before["version"] == 1
        assert after["context_digest"] == before["context_digest"]
        assert after["rejection"] is None and after["effective_state"] == "submitted"


@pytest.mark.parametrize("damage", ["source", "decision", "digest", "actor", "missing_history"])
async def test_recovery_audit_detects_damaged_historical_decisions_after_resubmission(
    damage, auth_env
):
    script = recovery_script()
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        assert (await reject(admin, parent)).status_code == 200
        assert (await act(owner, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            assert all(count == 0 for count in (await script.rejection_findings(db)).values())
            if damage in {"source", "decision"}:
                await db.execute(
                    update(ReviewEvent)
                    .where(ReviewEvent.version == (1 if damage == "source" else 2))
                    .values(action="withdrawn")
                )
            elif damage == "digest":
                await db.execute(update(ReviewRejection).values(context_digest="0" * 64))
            elif damage == "actor":
                owner_id = await db.scalar(select(Property.owner_id))
                await db.execute(update(ReviewRejection).values(actor_user_id=owner_id))
            else:
                await db.execute(delete(ReviewRejection))
            assert sum((await script.rejection_findings(db)).values()) > 0
