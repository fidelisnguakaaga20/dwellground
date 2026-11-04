import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.models.auth import User, UserRole
from app.models.property import Property
from app.models.rental import RentalOffer
from app.models.review import ListingReview, ReviewEvent
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_availability import declare
from tests.auth.test_media import runtime
from tests.auth.test_photo import upload
from tests.auth.test_property import ROOT, create, landlord, write
from tests.auth.test_rental import save

pytestmark = pytest.mark.integration
FIELDS = {
    "label": "Synthetic Review Unit",
    "property_type": "flat",
    "bedrooms": 0,
    "bathrooms": 0,
    "furnishing": "unfurnished",
    "area_description": "Fictional review locality",
    "description": "Synthetic accommodation description",
    "private_address": "Fictional restricted review address",
}


async def prepare_review(auth_env, client):
    payload = await landlord(auth_env, client)
    parent = (await create(client, **FIELDS)).json()["id"]
    assert (await save(client, parent, available_from="2026-10-01")).status_code == 200
    assert (await declare(client, parent)).status_code == 200
    return payload, parent


async def read_review(client, parent):
    result = await client.get(f"{ROOT}/{parent}/review")
    assert result.status_code == 200
    return result.json()


async def act(client, parent, view=None, action="submit", **extra):
    view = await read_review(client, parent) if view is None else view
    return await write(
        client,
        f"/{parent}/review/{action}",
        {
            "expected_version": view["version"],
            "expected_context": view["context_digest"],
            **extra,
        },
    )


async def test_unknown_details_and_costs_block_submission_without_false_publication(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        parent = (await create(client)).json()["id"]
        view = await read_review(client, parent)
        assert not view["ready_for_submission"] and not view["can_submit"]
        assert not view["publication_eligible"] and view["state"] == "draft"
        assert all(item["status"] != "complete" for item in view["submission_checks"])
        assert (await act(client, parent, view)).status_code == 409
        assert (await client.get("/api/v1/rentals")).status_code == 404


async def test_submit_withdraw_resubmit_are_versioned_and_never_approve(auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare_review(auth_env, client)
        original = await read_review(client, parent)
        assert original["can_submit"] and all(
            c["status"] == "complete" for c in original["submission_checks"]
        )
        result = await act(client, parent, original)
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        view = result.json()
        assert (
            view["effective_state"] == "submitted"
            and view["version"] == 1
            and not view["can_submit"]
        )
        assert not view["publication_eligible"] and view["can_withdraw"]
        assert "Fictional restricted review address" not in result.text
        assert "owner@example.com" not in result.text
        assert all(c["status"] != "complete" for c in view["publication_checks"])
        assert (await act(client, parent, original)).status_code == 409  # lost-ack replay
        assert (await act(client, parent, view)).status_code == 409  # duplicate current request
        withdrawn = await act(client, parent, view, "withdraw")
        assert withdrawn.status_code == 200 and withdrawn.json()["reason"] == "withdrawn"
        assert withdrawn.json()["version"] == 2 and withdrawn.json()["can_submit"]
        assert (await act(client, parent, view, "withdraw")).status_code == 409
        final = await act(client, parent, withdrawn.json())
        assert final.json()["version"] == 3 and final.json()["reason"] == "current"
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ListingReview)) == 1
            assert (
                await db.execute(select(ReviewEvent.action).order_by(ReviewEvent.version))
            ).scalars().all() == ["submitted", "withdrawn", "submitted"]


@pytest.mark.parametrize(
    "target",
    [
        "property",
        "costs",
        "contacts",
        "photo_add",
        "photo_add_remove",
        "photo_remove",
        "processing",
        "lifecycle",
    ],
)
async def test_exact_context_changes_invalidate_request_and_reject_stale_post(target, auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare_review(auth_env, client)
        photo = None
        if target in {"photo_remove", "processing"}:
            photo = (await upload(client, parent)).json()
        original = (await act(client, parent)).json()
        assert original["reason"] == "current"
        if target == "property":
            assert (
                await write(
                    client,
                    f"/{parent}",
                    {**FIELDS, "expected_version": 1, "label": "Changed synthetic unit"},
                )
            ).status_code == 200
        elif target == "costs":
            assert (
                await save(client, parent, 1, available_from="2026-10-01", rent_amount_kobo=1)
            ).status_code == 200
        elif target == "contacts":
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(User).values(
                        phone_verified_at=datetime.now(UTC), verified_phone="+447700900111"
                    )
                )
        elif target == "lifecycle":
            async with auth_env.engine.begin() as db:
                await db.execute(update(User).values(lifecycle_version=User.lifecycle_version + 1))
        elif target == "photo_add":
            assert (await upload(client, parent)).status_code == 200
        elif target == "photo_add_remove":
            added = (await upload(client, parent)).json()
            assert (
                await write(
                    client, f"/{parent}/photos/{added['id']}/remove", {"expected_version": 1}
                )
            ).status_code == 200
        elif target == "photo_remove":
            assert (
                await write(
                    client, f"/{parent}/photos/{photo['id']}/remove", {"expected_version": 1}
                )
            ).status_code == 200
        else:
            from app.services.media import run_one

            assert await run_one(*runtime(client))  # unconfigured scanner => blocked, never clean
        view = await read_review(client, parent)
        assert view["reason"] == "changed" and view["effective_state"] == "draft"
        assert (
            not view["publication_eligible"]
            and view["context_digest"] != original["context_digest"]
        )
        assert (await act(client, parent, original)).status_code == 409
        if target not in {"property", "costs"}:
            assert (await act(client, parent, view)).json()["reason"] == "current"


async def test_availability_lapse_and_reconfirmation_keep_a_submitted_request_current(
    auth_env, monkeypatch
):
    """Availability is re-checked for submission and publication, not reviewed content."""
    async with auth_env.client() as client:
        _, parent = await prepare_review(auth_env, client)
        original = (await act(client, parent)).json()
        assert original["reason"] == "current"
        # Reconfirming or marking rented keeps the reviewed context unchanged.
        assert (await declare(client, parent, "available", 1)).status_code == 200
        assert (await declare(client, parent, "rented", 2)).status_code == 200
        rented = await read_review(client, parent)
        assert rented["context_digest"] == original["context_digest"]
        assert rented["reason"] == "current" and rented["effective_state"] == "submitted"
        assert not rented["ready_for_submission"] and not rented["can_submit"]
        assert (await declare(client, parent, "available", 3)).status_code == 200
        current = await read_review(client, parent)
        assert current["reason"] == "current" and current["ready_for_submission"]
        # Expiry is enforced on reads; the request stays current but cannot be resubmitted.
        deadline = datetime.fromisoformat(current["availability_expires_at"])
        monkeypatch.setattr("app.services.review.utc_now", lambda: deadline)
        view = await read_review(client, parent)
        assert view["context_digest"] == original["context_digest"]
        assert view["reason"] == "current" and view["effective_state"] == "submitted"
        assert not view["ready_for_submission"] and not view["can_submit"]
        assert (await act(client, parent, view)).status_code == 409
        assert (await act(client, parent, view, "withdraw")).status_code == 200


async def test_owner_isolation_roles_csrf_origin_strict_input_and_body_bounds(auth_env):
    async with auth_env.client() as owner, auth_env.client() as other, auth_env.client() as guest:
        _, parent = await prepare_review(auth_env, owner)
        path = f"{ROOT}/{parent}/review"
        view = await read_review(owner, parent)
        body = {"expected_version": 0, "expected_context": view["context_digest"]}
        assert (await guest.get(path)).status_code == 401
        assert (await act(guest, parent, view)).status_code == 401
        payload = await register(guest, "tenant@example.com")
        await login(guest, payload)
        assert (await guest.get(path)).status_code == 403
        assert (await act(guest, parent, view)).status_code == 403
        await landlord(auth_env, other, "other@example.com")
        for target in (parent, str(uuid.uuid4())):
            assert (await other.get(f"{ROOT}/{target}/review")).status_code == 404
            assert (await act(other, target, view)).status_code == 404
        assert (await owner.post(path + "/submit", json=body)).status_code == 403
        token = await csrf(owner)
        assert (
            await owner.post(
                path + "/submit",
                json=body,
                headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"},
            )
        ).status_code == 403
        for extra in (
            {"state": "approved"},
            {"publication_eligible": True},
            {"expected_version": True},
            {"expected_context": "x"},
            {"submitted_at": "2099-01-01"},
        ):
            assert (await act(owner, parent, view, **extra)).status_code == 422
        assert (
            await owner.post(
                path + "/submit",
                content=b"x" * 16385,
                headers={"X-CSRF-Token": token, "Content-Type": "application/json"},
            )
        ).status_code == 413
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(UserRole).where(UserRole.role == "landlord").values(role="administrator")
            )
        assert (await owner.get(path)).status_code == 401


@pytest.mark.parametrize("operation", ["archive", "closure"])
async def test_archive_or_closure_archives_request_transactionally(operation, auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare_review(auth_env, client)
        view = (await act(client, parent)).json()
        if operation == "archive":
            assert (
                await write(client, f"/{parent}/archive", {"expected_version": 1})
            ).status_code == 200
            view = await read_review(client, parent)
            assert view["effective_state"] == "archived" and view["version"] == 2
            assert not view["can_submit"] and not view["can_withdraw"]
            assert (await act(client, parent, view)).status_code == 409
        else:
            assert (
                await post(
                    client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            ).status_code == 202
            assert (await client.get(f"{ROOT}/{parent}/review")).status_code == 401
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(ListingReview.state)) == "archived"
            assert (
                await db.scalar(select(ReviewEvent.action).where(ReviewEvent.version == 2))
                == "archived"
            )


@pytest.mark.parametrize("target", ["submit", "archive", "costs"])
async def test_simultaneous_submit_and_edits_have_safe_serial_outcomes(target, auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload, parent = await prepare_review(auth_env, first)
        assert (await login(second, payload)).status_code == 200
        view = await read_review(first, parent)
        tokens = await asyncio.gather(csrf(first), csrf(second))

        async def send(client, token):
            return await client.post(
                f"{ROOT}/{parent}/review/submit",
                json={"expected_version": 0, "expected_context": view["context_digest"]},
                headers={"X-CSRF-Token": token},
            )

        async def change():
            if target == "submit":
                return await send(second, tokens[1])
            if target == "archive":
                return await write(second, f"/{parent}/archive", {"expected_version": 1})
            return await save(second, parent, 1, available_from="2026-10-01", rent_amount_kobo=1)

        results = await asyncio.wait_for(
            asyncio.gather(send(first, tokens[0]), change()), timeout=30
        )
        codes = sorted(result.status_code for result in results)
        assert codes == [200, 409] if target == "submit" else codes in ([200, 200], [200, 409])
        final = await read_review(first, parent)
        assert final["effective_state"] == (
            "submitted" if target == "submit" else "archived" if target == "archive" else "draft"
        )
        assert not final["publication_eligible"]


async def test_event_failure_rolls_back_submission_withdrawal_archive_and_closure(
    auth_env, monkeypatch
):
    from app.services.review import record_event

    async with auth_env.client() as client:
        _, parent = await prepare_review(auth_env, client)

        def fail(*args):
            raise SQLAlchemyError("synthetic review event failure")

        monkeypatch.setattr("app.services.review.record_event", fail)
        assert (await act(client, parent)).status_code == 503
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ListingReview)) == 0
        monkeypatch.setattr("app.services.review.record_event", record_event)
        view = (await act(client, parent)).json()
        monkeypatch.setattr("app.services.review.record_event", fail)
        assert (await act(client, parent, view, "withdraw")).status_code == 503
        assert (
            await write(client, f"/{parent}/archive", {"expected_version": 1})
        ).status_code == 503
        assert (
            await post(client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 503
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(Property.state)) == "draft"
            assert await db.scalar(select(RentalOffer.state)) == "draft"
            assert await db.scalar(select(User.status)) == "active"
            assert await db.scalar(select(ListingReview.version)) == 1
            assert await db.scalar(select(ListingReview.state)) == "submitted"


async def test_durable_quotas_cover_review_actions(auth_env):
    async with auth_env.client(property_write_limit=4) as client:
        _, parent = await prepare_review(auth_env, client)
        view = (await act(client, parent)).json()
        cookies = dict(client.cookies)
    async with auth_env.client(property_write_limit=4) as client:
        client.cookies.update(cookies)
        assert (await act(client, parent, view, "withdraw")).status_code == 429


async def test_constraints_and_migration_preserve_drafts_without_inferred_requests(auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare_review(auth_env, client)
        assert (await act(client, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            for values in (
                {"state": "approved"},
                {"version": 0},
                {"availability_version": 0},
                {"context_digest": "x" * 64},
            ):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(update(ListingReview).values(**values))
    await migrate(auth_env.database_url, "downgrade", "0011_rental_availability")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(func.count()).select_from(Property)) == 1
        assert await db.scalar(select(func.count()).select_from(RentalOffer)) == 1
        assert await db.scalar(select(func.count()).select_from(ListingReview)) == 0
