import asyncio
import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.models.auth import User, UserRole
from app.models.listing_details import AMENITIES, ListingDetails, ListingDetailsEvent
from app.models.property import Property, PropertyEvent
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_availability import declare
from tests.auth.test_property import ROOT, create, landlord, write
from tests.auth.test_review import act, prepare_review, read_review

pytestmark = pytest.mark.integration
VALUES = {
    **dict.fromkeys(AMENITIES, "absent"),
    "share_phone": False,
    "share_whatsapp": False,
    "share_viewing_address": False,
}


async def read(client, parent):
    result = await client.get(f"{ROOT}/{parent}/details")
    assert result.status_code == 200
    return result.json()


async def save_details(client, parent, view=None, **changes):
    view = await read(client, parent) if view is None else view
    return await write(
        client,
        f"/{parent}/details",
        {
            **VALUES,
            "expected_version": view["version"],
            "expected_property_version": view["property_version"],
            **changes,
        },
    )


async def test_missing_unknown_and_refused_answers_are_distinct_and_private(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        parent = (await create(client, private_address="Fictional private address")).json()["id"]
        view = await read(client, parent)
        assert view["version"] == 0 and not view["complete"]
        assert all(view[name] == "unknown" for name in AMENITIES)
        assert all(
            view[name] is None
            for name in ("share_phone", "share_whatsapp", "share_viewing_address")
        )
        unknown = await save_details(client, parent, view, water_supply="unknown", share_phone=None)
        assert unknown.status_code == 200 and not unknown.json()["complete"]
        result = await save_details(client, parent)
        assert result.status_code == 200 and result.json()["complete"]
        assert result.json()["share_phone"] is False and result.json()["parking"] == "absent"
        assert result.json()["version"] == 2 and result.json()["property_version"] == 3
        assert "no-store" in result.headers["cache-control"]
        assert (
            "owner@example.com" not in result.text
            and "Fictional private address" not in result.text
        )
        review = await read_review(client, parent)
        assert (
            next(c for c in review["publication_checks"] if c["key"] == "preferences")["status"]
            == "complete"
        )
        assert not review["publication_eligible"]


async def test_changes_and_reversion_invalidate_availability_and_review_without_resurrection(
    auth_env,
):
    async with auth_env.client() as client:
        _, parent = await prepare_review(auth_env, client)
        original = (await act(client, parent)).json()
        assert (await save_details(client, parent)).status_code == 200
        assert (await read_review(client, parent))["reason"] == "changed"
        assert (await client.get(f"{ROOT}/{parent}/availability")).json()["reason"] == "changed"
        assert (await act(client, parent, original)).status_code == 409
        assert (
            await declare(client, parent, version=1, expected_property_version=2)
        ).status_code == 200
        current = (await act(client, parent)).json()
        assert current["reason"] == "current"
        assert (await save_details(client, parent, share_phone=True)).status_code == 200
        assert (await save_details(client, parent, share_phone=False)).status_code == 200
        reverted = await read_review(client, parent)
        assert (
            reverted["reason"] == "changed"
            and reverted["context_digest"] != current["context_digest"]
        )
        assert not reverted["publication_eligible"]


async def test_stale_replay_and_concurrent_writes_do_not_overwrite_choices(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await landlord(auth_env, first)
        parent = (await create(first)).json()["id"]
        assert (await login(second, payload)).status_code == 200
        view = await read(first, parent)
        responses = await asyncio.wait_for(
            asyncio.gather(
                save_details(first, parent, view, share_phone=True),
                save_details(second, parent, view, share_phone=False),
            ),
            timeout=30,
        )
        assert sorted(r.status_code for r in responses) == [200, 409]
        final = await read(first, parent)
        assert final["version"] == 1 and final["property_version"] == 2
        assert final["share_phone"] == next(
            r.json()["share_phone"] for r in responses if r.status_code == 200
        )
        assert (await save_details(first, parent, view)).status_code == 409
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(ListingDetailsEvent)) == 1


async def test_creation_retry_contract_is_unchanged_after_settings_save(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        request_id = str(uuid.uuid4())
        parent = (await create(client, request_id=request_id)).json()["id"]
        assert (await save_details(client, parent)).status_code == 200
        retried = await create(client, request_id=request_id)
        assert retried.status_code == 200 and retried.json()["id"] == parent
        assert (await read(client, parent))["version"] == 1


async def test_owner_role_lifecycle_and_security_guards(auth_env):
    async with auth_env.client() as owner, auth_env.client() as other, auth_env.client() as guest:
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        path = f"{ROOT}/{parent}/details"
        view = await read(owner, parent)
        body = {**VALUES, "expected_version": 0, "expected_property_version": 1}
        assert (await guest.get(path)).status_code == 401
        assert (await save_details(guest, parent, view)).status_code == 401
        account = await register(guest, "tenant@example.com")
        await login(guest, account)
        assert (await guest.get(path)).status_code == 403
        assert (await save_details(guest, parent, view)).status_code == 403
        await landlord(auth_env, other, "other@example.com")
        for target in (parent, str(uuid.uuid4())):
            assert (await other.get(f"{ROOT}/{target}/details")).status_code == 404
            assert (await save_details(other, target, view)).status_code == 404
        assert (await owner.post(path, json=body)).status_code == 403
        token = await csrf(owner)
        assert (
            await owner.post(
                path, json=body, headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"}
            )
        ).status_code == 403
        assert (
            await owner.post(
                path,
                content=b"x" * 16385,
                headers={"X-CSRF-Token": token, "Content-Type": "application/json"},
            )
        ).status_code == 413
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(UserRole).where(UserRole.role == "landlord").values(role="administrator")
            )
        assert (await owner.get(path)).status_code == 401
        assert (await save_details(owner, parent, view)).status_code == 401


@pytest.mark.parametrize(
    "changes",
    [
        {"share_phone": "false"},
        {"share_whatsapp": 1},
        {"share_viewing_address": "yes"},
        {"parking": True},
        {"water_supply": "guaranteed"},
        {"expected_version": True},
        {"expected_property_version": 0},
        {"state": "approved"},
        {"owner_id": str(uuid.uuid4())},
    ],
)
async def test_invalid_and_injected_choices_are_rejected(changes, auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        parent = (await create(client)).json()["id"]
        assert (await save_details(client, parent, **changes)).status_code == 422
        assert (await read(client, parent))["version"] == 0


@pytest.mark.parametrize("operation", ["archive", "closure", "suspend"])
async def test_lifecycle_retains_choices_and_prevents_further_writes(operation, auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        parent = (await create(client)).json()["id"]
        view = (await save_details(client, parent)).json()
        if operation == "archive":
            assert (
                await write(client, f"/{parent}/archive", {"expected_version": 2})
            ).status_code == 200
            assert not (await read(client, parent))["can_update"]
            assert (await save_details(client, parent, view)).status_code == 409
        elif operation == "closure":
            assert (
                await post(
                    client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            ).status_code == 202
            assert (await client.get(f"{ROOT}/{parent}/details")).status_code == 401
        else:
            async with auth_env.engine.begin() as db:
                await db.execute(update(User).values(status="suspended"))
            assert (await client.get(f"{ROOT}/{parent}/details")).status_code == 401
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(ListingDetails.version)) == 1
            assert await db.scalar(select(func.count()).select_from(ListingDetailsEvent)) == 1


async def test_event_failure_rolls_back_new_and_existing_settings_and_parent_version(
    auth_env, monkeypatch
):
    from app.services.listing_details import record_event

    def fail(*args):
        raise SQLAlchemyError("synthetic settings event failure")

    async with auth_env.client() as client:
        await landlord(auth_env, client)
        parent = (await create(client)).json()["id"]
        monkeypatch.setattr("app.services.listing_details.record_event", fail)
        assert (await save_details(client, parent)).status_code == 503
        assert (await read(client, parent))["version"] == 0
        monkeypatch.setattr("app.services.listing_details.record_event", record_event)
        view = (await save_details(client, parent)).json()
        monkeypatch.setattr("app.services.listing_details.record_event", fail)
        assert (await save_details(client, parent, view, share_phone=True)).status_code == 503
        final = await read(client, parent)
        assert (
            final["version"] == 1
            and final["property_version"] == 2
            and final["share_phone"] is False
        )
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(PropertyEvent)) == 2
            assert await db.scalar(select(func.count()).select_from(ListingDetailsEvent)) == 1


async def test_durable_write_quota_covers_settings(auth_env):
    async with auth_env.client(property_write_limit=2) as client:
        await landlord(auth_env, client)
        parent = (await create(client)).json()["id"]
        view = (await save_details(client, parent)).json()
        cookies = dict(client.cookies)
    async with auth_env.client(property_write_limit=2) as client:
        client.cookies.update(cookies)
        assert (await save_details(client, parent, view)).status_code == 429


async def test_database_constraints_and_additive_migration_preserve_parent(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        parent = (await create(client)).json()["id"]
        assert (await save_details(client, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            for values in ({"version": 0}, {"parking": "approved"}):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(update(ListingDetails).values(**values))
    await migrate(auth_env.database_url, "downgrade", "0012_owner_review")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(Property.version)) == 2
        assert await db.scalar(select(func.count()).select_from(ListingDetails)) == 0
