import asyncio
import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.models.auth import User
from app.models.rental import RentalCharge, RentalEvent, RentalOffer
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_property import ROOT, create, landlord, write
from tests.rental_fixtures import example

pytestmark = pytest.mark.integration


async def property_record(auth_env, client, email="owner@example.com"):
    payload = await landlord(auth_env, client, email)
    response = await create(client, private_address="Fictional private address")
    return payload, response.json()["id"]


async def save(client, property_id, version=0, **extra):
    return await write(
        client, f"/{property_id}/rental-offer", {**example(), "expected_version": version, **extra}
    )


async def test_private_rent_terms_roundtrip_exact_example_and_versioning(auth_env):
    async with auth_env.client() as client:
        _, property_id = await property_record(auth_env, client)
        path = f"{ROOT}/{property_id}/rental-offer"
        assert (await client.get(path)).json() == {"offer": None}
        result = await save(client, property_id)
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        offer = result.json()["offer"]
        assert offer["costs"]["total_mandatory_move_in_kobo"] == 235_000_000
        assert offer["costs"]["required_refundable_deposits_kobo"] == 10_000_000
        assert offer["property_id"] == property_id and offer["version"] == 1
        assert "Fictional private address" not in result.text
        assert (await save(client, property_id)).status_code == 409
        updated = await save(client, property_id, 1, rent_amount_kobo=200_000_001)
        assert updated.json()["offer"]["version"] == 2
        assert updated.json()["offer"]["costs"]["total_mandatory_move_in_kobo"] == 235_000_001
        assert (await client.get(path)).json() == updated.json()
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(func.count()).select_from(RentalCharge)) == 5
            events = (await connection.execute(select(RentalEvent.action))).scalars().all()
            assert events == ["created", "updated"]


async def test_unknown_costs_can_be_saved_without_false_total_or_publication(auth_env):
    async with auth_env.client() as client:
        _, property_id = await property_record(auth_env, client)
        response = await write(client, f"/{property_id}/rental-offer", {"expected_version": 0})
        assert response.status_code == 200
        costs = response.json()["offer"]["costs"]
        assert costs["complete"] is False and costs["total_mandatory_move_in_kobo"] is None
        assert (await client.get("/api/v1/rentals")).status_code == 404


async def test_offer_read_and_write_deny_other_owners_guests_and_tenants(auth_env):
    async with auth_env.client() as first, auth_env.client() as second, auth_env.client() as guest:
        _, property_id = await property_record(auth_env, first)
        assert (await save(first, property_id)).status_code == 200
        path = f"{ROOT}/{property_id}/rental-offer"
        assert (await guest.get(path)).status_code == 401
        payload = await register(guest, email="tenant@example.com")
        assert (await login(guest, payload)).status_code == 200
        assert (await guest.get(path)).status_code == 403
        await landlord(auth_env, second, "second@example.com")
        for target in (property_id, str(uuid.uuid4())):
            assert (await second.get(f"{ROOT}/{target}/rental-offer")).status_code == 404
            assert (await save(second, target)).status_code == 404


async def test_concurrent_creation_and_editing_cannot_duplicate_current_offer(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload, property_id = await property_record(auth_env, first)
        assert (await login(second, payload)).status_code == 200
        tokens = await asyncio.gather(csrf(first), csrf(second))
        for version in (0, 1):
            results = await asyncio.wait_for(
                asyncio.gather(
                    *[
                        client.post(
                            f"{ROOT}/{property_id}/rental-offer",
                            json={**example(), "expected_version": version},
                            headers={"X-CSRF-Token": token},
                        )
                        for client, token in zip((first, second), tokens, strict=True)
                    ]
                ),
                timeout=30,
            )
            assert sorted(result.status_code for result in results) == [200, 409]
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(func.count()).select_from(RentalOffer)) == 1
            assert await connection.scalar(select(func.count()).select_from(RentalCharge)) == 5


@pytest.mark.parametrize("operation", ["archive", "closure"])
async def test_parent_archive_and_closure_archive_offers_without_reopening(operation, auth_env):
    async with auth_env.client() as client:
        _, property_id = await property_record(auth_env, client)
        assert (await save(client, property_id)).status_code == 200
        if operation == "archive":
            assert (
                await write(client, f"/{property_id}/archive", {"expected_version": 1})
            ).status_code == 200
            result = (await client.get(f"{ROOT}/{property_id}/rental-offer")).json()["offer"]
            assert result["state"] == "archived" and result["version"] == 2
            assert (await save(client, property_id, 2)).status_code == 409
        else:
            assert (
                await post(
                    client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            ).status_code == 202
            assert (await client.get(f"{ROOT}/{property_id}/rental-offer")).status_code == 401
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(RentalOffer.state)) == "archived"
            assert (
                "archived" in (await connection.execute(select(RentalEvent.action))).scalars().all()
            )


async def test_offer_failures_roll_back_terms_charges_and_archive(auth_env, monkeypatch):
    async with auth_env.client() as client:
        _, property_id = await property_record(auth_env, client)
        original = (await save(client, property_id)).json()
        from app.api.rental import record_event

        def unavailable(*args):
            raise SQLAlchemyError("synthetic failure")

        monkeypatch.setattr("app.api.rental.record_event", unavailable)
        assert (await save(client, property_id, 1, rent_amount_kobo=1)).status_code == 503
        assert (await client.get(f"{ROOT}/{property_id}/rental-offer")).json() == original
        monkeypatch.setattr("app.api.rental.record_event", record_event)
        monkeypatch.setattr("app.services.rental.record_event", unavailable)
        assert (
            await write(client, f"/{property_id}/archive", {"expected_version": 1})
        ).status_code == 503
        assert (await client.get(f"{ROOT}/{property_id}/rental-offer")).json() == original


async def test_strict_cost_inputs_and_origin_csrf_are_enforced(auth_env):
    async with auth_env.client() as client:
        _, property_id = await property_record(auth_env, client)
        path = f"{ROOT}/{property_id}/rental-offer"
        assert (await client.post(path, json={"expected_version": 0})).status_code == 403
        token = await csrf(client)
        assert (
            await client.post(
                path,
                json={"expected_version": 0},
                headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"},
            )
        ).status_code == 403
        for extra in (
            {"agency_charge_kobo": 100},
            {"state": "approved"},
            {"costs": {}},
            {"rent_amount_kobo": 1.5},
            {"currency": "USD"},
            {"expected_version": True},
        ):
            assert (await save(client, property_id, **extra)).status_code == 422
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(User).values(status="suspended"))
        assert (await client.get(path)).status_code == 401


async def test_single_connection_and_durable_write_quotas(auth_env, monkeypatch):
    def single_connection(settings):
        return create_async_engine(
            settings.database_url.get_secret_value(), pool_size=1, max_overflow=0, pool_timeout=0.2
        )

    monkeypatch.setattr("app.main.create_database_engine", single_connection)
    async with auth_env.client(property_write_limit=2) as client:
        _, property_id = await property_record(auth_env, client)
        assert (await save(client, property_id)).status_code == 200
        cookies = dict(client.cookies)
    async with auth_env.client(property_write_limit=2) as client:
        client.cookies.update(cookies)
        assert (await save(client, property_id, 1)).status_code == 429


async def test_database_constraints_and_migration_roundtrip(auth_env):
    async with auth_env.client() as client:
        _, property_id = await property_record(auth_env, client)
        assert (await save(client, property_id)).status_code == 200
        async with auth_env.engine.begin() as connection:
            for values in ({"currency": "USD"}, {"rent_amount_kobo": -1}, {"state": "approved"}):
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(update(RentalOffer).values(**values))
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(
                        RentalOffer.__table__.insert().values(
                            id=uuid.uuid4(), property_id=uuid.UUID(property_id)
                        )
                    )
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(
                        update(RentalCharge).values(amount_kobo=0, due_before_move_in_kobo=1)
                    )
    await migrate(auth_env.database_url, "downgrade", "0007_property_drafts")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
