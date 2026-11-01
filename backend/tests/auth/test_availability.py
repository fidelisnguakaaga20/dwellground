import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.models.auth import User, UserRole
from app.models.availability import AvailabilityEvent, RentalAvailability
from app.models.property import Property
from app.models.rental import RentalOffer
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_property import ROOT, landlord, write
from tests.auth.test_rental import property_record, save

pytestmark = pytest.mark.integration
NOW = datetime(2026, 10, 27, tzinfo=UTC)


async def declare(client, property_id, state="available", version=0, **extra):
    return await write(
        client,
        f"/{property_id}/availability",
        {
            "state": state,
            "expected_version": version,
            "expected_property_version": 1,
            "expected_offer_version": 1,
            **extra,
        },
    )


async def prepare(auth_env, client):
    payload, property_id = await property_record(auth_env, client)
    assert (await save(client, property_id)).status_code == 200
    return payload, property_id


async def test_declarations_separate_from_costs_and_expire_on_read_without_worker(
    auth_env, monkeypatch
):
    clock = [NOW]
    monkeypatch.setattr("app.services.availability.utc_now", lambda: clock[0])
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        path = f"{ROOT}/{property_id}/availability"
        initial = (await client.get(path)).json()
        assert initial["state"] == "unknown" and initial["version"] == 0
        result = await declare(client, property_id)
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        row = result.json()
        assert row["fresh"] and row["state"] == "available" and row["version"] == 1
        assert row["expires_at"] == "2026-11-03T00:00:00Z"
        assert "address" not in result.text and "phone" not in result.text
        clock[0] += timedelta(days=7)
        expired = (await client.get(path)).json()
        assert expired["reason"] == "expired" and expired["effective_state"] == "unknown"
        assert expired["state"] == "available" and expired["version"] == 1
        # Replay cannot move the deadline, and an explicit latest-version reconfirmation can.
        assert (await declare(client, property_id)).status_code == 409
        renewed = (await declare(client, property_id, version=1)).json()
        assert renewed["fresh"] and renewed["expires_at"] == "2026-11-10T00:00:00Z"
        for version, state in enumerate(("pending", "rented", "withdrawn"), start=2):
            row = (await declare(client, property_id, state, version)).json()
            assert (
                row["effective_state"] == state and row["expires_at"] is None and not row["fresh"]
            )
        assert (await client.get("/api/v1/rentals")).status_code == 404
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(RentalOffer.version)) == 1
            assert await connection.scalar(select(func.count()).select_from(AvailabilityEvent)) == 5


@pytest.mark.parametrize("target", ["property", "offer"])
async def test_edits_require_reconfirmation_and_reject_stale_read_versions(target, auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        assert (await declare(client, property_id)).status_code == 200
        if target == "offer":
            assert (await save(client, property_id, 1, rent_amount_kobo=1)).status_code == 200
            extra = {"expected_offer_version": 2}
        else:
            assert (
                await write(
                    client, f"/{property_id}", {"label": "Changed unit", "expected_version": 1}
                )
            ).status_code == 200
            extra = {"expected_property_version": 2}
        status = (await client.get(f"{ROOT}/{property_id}/availability")).json()
        assert status["reason"] == "changed" and not status["fresh"]
        assert (await declare(client, property_id, version=1)).status_code == 409
        renewed = await declare(client, property_id, version=1, **extra)
        assert renewed.status_code == 200 and renewed.json()["fresh"]


async def test_requires_existing_offer_without_promoting_incomplete_costs(auth_env):
    async with auth_env.client() as client:
        _, property_id = await property_record(auth_env, client)
        status = (await client.get(f"{ROOT}/{property_id}/availability")).json()
        assert not status["can_update"] and status["offer_id"] is None
        assert (await declare(client, property_id)).status_code == 409
        assert (
            await write(client, f"/{property_id}/rental-offer", {"expected_version": 0})
        ).status_code == 200
        assert (await declare(client, property_id)).status_code == 200
        offer = (await client.get(f"{ROOT}/{property_id}/rental-offer")).json()["offer"]
        assert not offer["costs"]["complete"] and offer["state"] == "draft"


async def test_denies_guest_tenant_other_owner_and_changed_privileges(auth_env):
    async with auth_env.client() as owner, auth_env.client() as other, auth_env.client() as guest:
        _, property_id = await prepare(auth_env, owner)
        path = f"{ROOT}/{property_id}/availability"
        assert (await guest.get(path)).status_code == 401
        assert (await declare(guest, property_id)).status_code == 401
        payload = await register(guest, "tenant@example.com")
        assert (await login(guest, payload)).status_code == 200
        assert (await guest.get(path)).status_code == 403
        assert (await declare(guest, property_id)).status_code == 403
        await landlord(auth_env, other, "other@example.com")
        for target in (property_id, str(uuid.uuid4())):
            assert (await other.get(f"{ROOT}/{target}/availability")).status_code == 404
            assert (await declare(other, target)).status_code == 404
        # Privileged capability is never an ownership override; role changes invalidate sessions.
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(UserRole).where(UserRole.role == "landlord").values(role="administrator")
            )
        assert (await owner.get(path)).status_code == 401


async def test_strict_input_csrf_origin_and_body_bounds(auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        path = f"{ROOT}/{property_id}/availability"
        body = {
            "state": "available",
            "expected_version": 0,
            "expected_property_version": 1,
            "expected_offer_version": 1,
        }
        assert (await client.post(path, json=body)).status_code == 403
        token = await csrf(client)
        assert (
            await client.post(
                path, json=body, headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"}
            )
        ).status_code == 403
        for extra in (
            {"state": "approved"},
            {"state": "unknown"},
            {"expires_at": "2099-01-01"},
            {"fresh": True},
            {"expected_version": True},
            {"expected_property_version": 0},
            {"expected_offer_version": "1"},
            {"published": True},
        ):
            assert (await declare(client, property_id, **extra)).status_code == 422
        assert (
            await client.post(
                path,
                content=b"x" * 16385,
                headers={"X-CSRF-Token": token, "Content-Type": "application/json"},
            )
        ).status_code == 413


@pytest.mark.parametrize("operation", ["archive", "closure"])
async def test_archive_and_closure_withdraw_atomically(operation, auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        assert (await declare(client, property_id)).status_code == 200
        if operation == "archive":
            assert (
                await write(client, f"/{property_id}/archive", {"expected_version": 1})
            ).status_code == 200
            status = (await client.get(f"{ROOT}/{property_id}/availability")).json()
            assert status["reason"] == "archived" and status["effective_state"] == "withdrawn"
            assert not status["can_update"] and not status["fresh"]
            assert (await declare(client, property_id, version=2)).status_code == 409
        else:
            assert (
                await post(
                    client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            ).status_code == 202
            assert (await client.get(f"{ROOT}/{property_id}/availability")).status_code == 401
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(RentalAvailability.state)) == "withdrawn"
            assert await connection.scalar(select(RentalAvailability.expires_at)) is None
            assert await connection.scalar(select(RentalAvailability.version)) == 2
            assert (
                await connection.scalar(
                    select(AvailabilityEvent.action).where(AvailabilityEvent.version == 2)
                )
                == "archived"
            )


@pytest.mark.parametrize("target", ["availability", "terms", "property", "archive"])
async def test_concurrent_writes_have_serializable_outcomes(target, auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload, property_id = await prepare(auth_env, first)
        assert (await login(second, payload)).status_code == 200
        await declare(first, property_id)
        tokens = await asyncio.gather(csrf(first), csrf(second))

        async def confirm(client, token):
            return await client.post(
                f"{ROOT}/{property_id}/availability",
                json={
                    "state": "available",
                    "expected_version": 1,
                    "expected_property_version": 1,
                    "expected_offer_version": 1,
                },
                headers={"X-CSRF-Token": token},
            )

        async def change():
            if target == "availability":
                return await confirm(second, tokens[1])
            if target == "terms":
                return await save(second, property_id, 1, rent_amount_kobo=1)
            if target == "property":
                return await write(
                    second, f"/{property_id}", {"label": "Changed unit", "expected_version": 1}
                )
            return await write(second, f"/{property_id}/archive", {"expected_version": 1})

        results = await asyncio.wait_for(
            asyncio.gather(confirm(first, tokens[0]), change()), timeout=30
        )
        codes = sorted(result.status_code for result in results)
        assert (
            codes == [200, 409] if target == "availability" else codes in ([200, 200], [200, 409])
        )
        status = (await first.get(f"{ROOT}/{property_id}/availability")).json()
        assert status["fresh"] is (target == "availability")
        async with auth_env.engine.connect() as connection:
            assert (
                await connection.scalar(select(func.count()).select_from(RentalAvailability)) == 1
            )


async def test_event_failure_rolls_back_declaration_and_parent_lifecycle(auth_env, monkeypatch):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)

        def fail(*args):
            raise SQLAlchemyError("synthetic event write failure")

        from app.services.availability import record_event

        monkeypatch.setattr("app.services.availability.record_event", fail)
        assert (await declare(client, property_id)).status_code == 503
        async with auth_env.engine.connect() as connection:
            assert (
                await connection.scalar(select(func.count()).select_from(RentalAvailability)) == 0
            )
        monkeypatch.setattr("app.services.availability.record_event", record_event)
        assert (await declare(client, property_id)).status_code == 200
        monkeypatch.setattr("app.services.availability.record_event", fail)
        assert (await declare(client, property_id, "rented", 1)).status_code == 503
        assert (
            await write(client, f"/{property_id}/archive", {"expected_version": 1})
        ).status_code == 503
        assert (
            await post(client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 503
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(Property.state)) == "draft"
            assert await connection.scalar(select(RentalOffer.state)) == "draft"
            assert await connection.scalar(select(User.status)) == "active"
            assert await connection.scalar(select(RentalAvailability.state)) == "available"
            assert await connection.scalar(select(RentalAvailability.version)) == 1


async def test_write_quotas_are_durable(auth_env):
    async with auth_env.client(property_write_limit=3) as client:
        _, property_id = await prepare(auth_env, client)
        assert (await declare(client, property_id)).status_code == 200
        cookies = dict(client.cookies)
    async with auth_env.client(property_write_limit=3) as client:
        client.cookies.update(cookies)
        assert (await declare(client, property_id, "rented", 1)).status_code == 429


async def test_constraints_and_migration_preserve_existing_offers_without_inferred_availability(
    auth_env,
):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        assert (await declare(client, property_id)).status_code == 200
        async with auth_env.engine.begin() as connection:
            for values in (
                {"state": "approved"},
                {"version": 0},
                {"property_version": 0},
                {"expires_at": None},
                {"expires_at": NOW - timedelta(days=1)},
                {"state": "rented"},
            ):
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(update(RentalAvailability).values(**values))
    await migrate(auth_env.database_url, "downgrade", "0010_media_jobs")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(RentalOffer)) == 1
        assert await connection.scalar(select(func.count()).select_from(RentalAvailability)) == 0
