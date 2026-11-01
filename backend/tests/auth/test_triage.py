import asyncio
import uuid
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.permissions import permissions_for
from app.models.auth import AuthSession, User, UserRole
from app.models.property import Property
from app.models.rental import RentalCharge
from app.models.review import ListingReview
from app.models.triage import ReviewChangeRequest
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_availability import declare
from tests.auth.test_lifecycle import administrator
from tests.auth.test_listing_details import save_details
from tests.auth.test_photo import upload
from tests.auth.test_property import write
from tests.auth.test_rental import save
from tests.auth.test_review import FIELDS, act, prepare_review, read_review

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/admin/listing-reviews"


async def prepare(auth_env, owner, admin):
    payload, parent = await prepare_review(auth_env, owner)
    assert (await act(owner, parent)).status_code == 200
    await administrator(auth_env, admin)
    return payload, parent


async def read(admin, parent):
    response = await admin.get(f"{ROOT}/{parent}")
    assert response.status_code == 200
    return response.json()


async def correct(admin, parent, view=None, **extra):
    view = await read(admin, parent) if view is None else view
    return await post(
        admin,
        f"admin/listing-reviews/{parent}/request-changes",
        {
            "expected_version": view["review_version"],
            "expected_context": view["context_digest"],
            "reasons": ["amenities", "sharing_choices"],
            **extra,
        },
    )


async def test_triage_whitelists_facts_never_opens_files_and_owner_explicitly_resubmits(
    auth_env, monkeypatch
):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare_review(auth_env, owner)
        photo = (await upload(owner, parent)).json()
        assert photo["id"]
        assert (await act(owner, parent)).status_code == 200
        await administrator(auth_env, admin)
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(Property).values(
                    label="Hidden owner label",
                    area_description="Hidden area text",
                    description="Hidden listing text",
                )
            )
            await db.execute(update(RentalCharge).values(receiving_party="Hidden recipient value"))
        original_open = Path.open

        def guarded_open(path, *args, **kwargs):
            assert not any(part in ("photos", "derivatives") for part in path.parts)
            return original_open(path, *args, **kwargs)

        with monkeypatch.context() as guarded:
            guarded.setattr(Path, "open", guarded_open)
            queue = await admin.get(ROOT, params={"page_size": 1})
            assert queue.status_code == 200 and "no-store" in queue.headers["cache-control"]
            assert set(queue.json()["items"][0]) == {
                "property_id",
                "review_version",
                "submitted_at",
            }
            result = await admin.get(f"{ROOT}/{parent}")
            assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
            for private in (
                "Hidden owner label",
                "Hidden area text",
                "Hidden listing text",
                "Hidden recipient value",
                FIELDS["private_address"],
                "owner@example.com",
                "Synthetic Resident",
                photo["id"],
            ):
                assert private not in result.text and private not in queue.text
            view = result.json()
            assert view["can_request_changes"] and not view["publication_eligible"]
            assert (
                view["facts"]["bedrooms"] == 0 and view["facts"]["costs"]["agency_charge_kobo"] == 0
            )
            changed = await correct(admin, parent, view)
        assert (
            changed.status_code == 200 and changed.json()["effective_state"] == "changes_requested"
        )
        assert not changed.json()["can_request_changes"]
        assert (await correct(admin, parent, view)).status_code == 409
        assert (await admin.get(ROOT)).json()["items"] == []
        feedback = await read_review(owner, parent)
        assert (
            feedback["effective_state"] == "changes_requested" and feedback["state"] == "submitted"
        )
        assert feedback["change_request"]["is_latest_request"] and feedback["can_submit"]
        assert [r["code"] for r in feedback["change_request"]["reasons"]] == [
            "amenities",
            "sharing_choices",
        ]
        assert "actor_user_id" not in str(feedback["change_request"])
        # Explicit reaffirmation is a new request, never proof of correction or approval.
        new = (await act(owner, parent, feedback)).json()
        assert new["version"] == 2 and new["reason"] == "current"
        assert not new["change_request"]["is_latest_request"] and not new["publication_eligible"]
        assert len((await admin.get(ROOT)).json()["items"]) == 1
        assert (await correct(admin, parent)).status_code == 200
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ReviewChangeRequest)) == 2
            assert await db.scalar(select(ListingReview.version)) == 2


@pytest.mark.parametrize(
    "role", ["tenant", "landlord", "field_reporter", "property_verifier", "founder_private"]
)
async def test_non_administrators_cannot_triage_or_request_changes(role, auth_env):
    assert "listing_review:triage" not in permissions_for([role])
    assert "listing_review:triage" not in permissions_for(["research_analyst"])
    async with auth_env.client() as client:
        parent = str(uuid.uuid4())
        view = {"review_version": 1, "context_digest": "0" * 64}
        assert (await client.get(ROOT)).status_code == 401
        if role == "landlord":
            from tests.auth.test_property import landlord

            await landlord(auth_env, client)
        elif role == "tenant":
            await login(client, await register(client))
        else:
            await administrator(auth_env, client, role=role)
        assert (await client.get(ROOT)).status_code == 403
        assert (await client.get(f"{ROOT}/{parent}")).status_code == 403
        assert (await correct(client, parent, view)).status_code == 403


@pytest.mark.parametrize(
    "operation", ["draft", "withdraw", "archive", "closure", "suspend", "mixed_staff", "self"]
)
async def test_scope_excludes_ineligible_records_and_returns_uniform_not_found(operation, auth_env):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        view = await read(admin, parent)
        if operation == "draft":
            async with auth_env.engine.begin() as db:
                await db.execute(update(ListingReview).values(state="draft"))
        elif operation == "withdraw":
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
        assert (await admin.get(ROOT)).json()["items"] == []
        for target in (parent, str(uuid.uuid4())):
            assert (await admin.get(f"{ROOT}/{target}")).status_code == 404
            assert (await correct(admin, target, view)).status_code == 404


async def test_mfa_permissions_csrf_origin_body_bounds_and_strict_reasons(auth_env):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        view = await read(admin, parent)
        body = {
            "expected_version": 1,
            "expected_context": view["context_digest"],
            "reasons": ["amenities"],
        }
        path = f"{ROOT}/{parent}/request-changes"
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
            {"reasons": []},
            {"reasons": ["amenities"] * 2},
            {"reasons": ["approve"]},
            {"reasons": ["amenities"] * 7},
            {"expected_version": True},
            {"expected_context": "bad"},
            {"note": "Private free text"},
            {"state": "approved"},
            {"actor_user_id": str(uuid.uuid4())},
        ):
            assert (await correct(admin, parent, view, **extra)).status_code == 422
        assert (await admin.get(ROOT, params={"page_size": 101})).status_code == 422
        assert (await admin.get(ROOT, params={"page": 0})).status_code == 422
        async with auth_env.engine.begin() as db:
            admin_id = await db.scalar(select(User.id).where(User.email == "admin@example.com"))
            await db.execute(
                update(AuthSession)
                .where(AuthSession.user_id == admin_id)
                .values(mfa_authenticated_at=None)
            )
        assert (await admin.get(ROOT)).status_code == 401
        assert (await admin.get(f"{ROOT}/{parent}")).status_code == 401
        assert (await correct(admin, parent, view)).status_code == 401


@pytest.mark.parametrize(
    "target", ["property", "costs", "availability", "photo", "details", "expiry"]
)
async def test_stale_or_expired_candidates_cannot_receive_changes(target, auth_env, monkeypatch):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        view = await read(admin, parent)
        if target == "property":
            assert (
                await write(
                    owner, f"/{parent}", {**FIELDS, "expected_version": 1, "label": "Changed unit"}
                )
            ).status_code == 200
        elif target == "costs":
            assert (await save(owner, parent, 1, rent_amount_kobo=1)).status_code == 200
        elif target == "availability":
            assert (await declare(owner, parent, "rented", 1)).status_code == 200
        elif target == "photo":
            assert (await upload(owner, parent)).status_code == 200
        elif target == "details":
            assert (await save_details(owner, parent)).status_code == 200
        else:
            deadline = datetime.fromisoformat(view["availability_expires_at"])
            monkeypatch.setattr("app.services.review.utc_now", lambda: deadline)
        # Queue entries are explicitly candidates, not a currentness assertion.
        assert len((await admin.get(ROOT)).json()["items"]) == 1
        assert not (await read(admin, parent))["can_request_changes"]
        assert (await correct(admin, parent, view)).status_code == 409


async def test_deadline_crossing_between_view_and_action_fails_closed(auth_env, monkeypatch):
    from app.services.triage import record_change

    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        view = await read(admin, parent)

        def cross(database, actor, current, codes):
            deadline = datetime.fromisoformat(view["availability_expires_at"])
            monkeypatch.setattr("app.services.review.utc_now", lambda: deadline)
            record_change(database, actor, current, codes)

        monkeypatch.setattr("app.services.triage.record_change", cross)
        assert (await correct(admin, parent, view)).status_code == 409
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ReviewChangeRequest)) == 0


@pytest.mark.parametrize(
    "action", ["two_staff", "resubmit", "withdraw", "archive", "closure", "edit"]
)
async def test_concurrent_owner_staff_actions_preserve_version_binding(action, auth_env):
    async with auth_env.client() as owner, auth_env.client() as admin, auth_env.client() as second:
        _, parent = await prepare(auth_env, owner, admin)
        view = await read(admin, parent)
        original = await read_review(owner, parent)
        if action == "two_staff":
            await administrator(auth_env, second, email="second-admin@example.com")

        async def other():
            if action == "two_staff":
                return await correct(second, parent, view)
            if action == "resubmit":
                return await act(owner, parent, original)
            if action == "withdraw":
                return await act(owner, parent, original, "withdraw")
            if action == "archive":
                return await write(owner, f"/{parent}/archive", {"expected_version": 1})
            if action == "closure":
                return await post(
                    owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            return await write(
                owner, f"/{parent}", {**FIELDS, "expected_version": 1, "label": "Edited unit"}
            )

        first, changed = await asyncio.wait_for(
            asyncio.gather(correct(admin, parent, view), other()), timeout=30
        )
        if action == "two_staff":
            assert sorted([first.status_code, changed.status_code]) == [200, 409]
        elif action == "resubmit":
            assert first.status_code == 200 and changed.status_code in (200, 409)
        else:
            assert changed.status_code == (202 if action == "closure" else 200)
            assert first.status_code in (200, 404, 409)
        async with auth_env.engine.connect() as db:
            count = await db.scalar(select(func.count()).select_from(ReviewChangeRequest))
            assert count <= 1
            if count:
                assert await db.scalar(select(ReviewChangeRequest.review_version)) == 1
        if action != "closure":
            result = await read_review(owner, parent)
            assert not result["publication_eligible"]
            if action in {"withdraw", "edit"}:
                assert result["effective_state"] == "draft"
            if action == "archive":
                assert result["effective_state"] == "archived"


async def test_flushed_audit_failure_rolls_back_and_quota_supports_one_connection(
    auth_env, monkeypatch
):
    def one(settings):
        return create_async_engine(
            settings.database_url.get_secret_value(), pool_size=1, max_overflow=0, pool_timeout=0.2
        )

    monkeypatch.setattr("app.main.create_database_engine", one)
    from app.services.triage import view as original_view

    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        current = await read(admin, parent)
        calls = 0

        async def fail_after_flush(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise SQLAlchemyError("Synthetic post-flush failure")
            return await original_view(*args)

        monkeypatch.setattr("app.services.triage.view", fail_after_flush)
        assert (await correct(admin, parent, current)).status_code == 503
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ReviewChangeRequest)) == 0
            assert await db.scalar(select(ListingReview.version)) == 1
        monkeypatch.setattr("app.services.triage.view", original_view)
        assert (await correct(admin, parent, current)).status_code == 200


async def test_durable_admin_quota_counts_replayed_actions(auth_env):
    async with auth_env.client() as owner, auth_env.client(auth_admin_mutation_limit=1) as admin:
        _, parent = await prepare(auth_env, owner, admin)
        current = await read(admin, parent)
        assert (await correct(admin, parent, current)).status_code == 200
        cookies = dict(admin.cookies)
    async with auth_env.client(auth_admin_mutation_limit=1) as admin:
        admin.cookies.update(cookies)
        assert (await correct(admin, parent, current)).status_code == 429


async def test_constraints_and_migration_preserve_owner_requests_without_inferred_decisions(
    auth_env,
):
    async with auth_env.client() as owner, auth_env.client() as admin:
        _, parent = await prepare(auth_env, owner, admin)
        assert (await correct(admin, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            for values in (
                {"reason_mask": 0},
                {"reason_mask": 64},
                {"review_version": 0},
                {"review_version": 999},
                {"context_digest": "x" * 64},
            ):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(update(ReviewChangeRequest).values(**values))
    await migrate(auth_env.database_url, "downgrade", "0013_listing_details")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(ListingReview.version)) == 1
        assert await db.scalar(select(func.count()).select_from(ReviewChangeRequest)) == 0
