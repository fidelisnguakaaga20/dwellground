import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.models.auth import AuthSession, User, UserRole
from app.models.property import LandlordActivation, Property, PropertyEvent
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_mfa import finish, provision, setup

pytestmark = pytest.mark.integration
ROOT = "/api/v1/landlord/properties"


async def verified_account(auth_env, client, email="owner@example.com"):
    payload = await register(client, email=email)
    assert (await login(client, payload)).status_code == 200
    # Synthetic fixture only; the browser journey exercises the actual email link.
    async with auth_env.engine.begin() as connection:
        await connection.execute(
            update(User).where(User.email == email).values(email_verified_at=datetime.now(UTC))
        )
    return payload


async def enable(client, **overrides):
    return await post(
        client, "landlord-enrollment", {"password": PASSWORD, "acknowledgement": True, **overrides}
    )


async def landlord(auth_env, client, email="owner@example.com"):
    payload = await verified_account(auth_env, client, email)
    result = await enable(client)
    assert result.status_code == 200
    return payload


async def write(client, suffix="", body=None):
    token = await csrf(client)
    return await client.post(ROOT + suffix, json=body or {}, headers={"X-CSRF-Token": token})


async def create(client, **extra):
    return await write(
        client, body={"request_id": str(uuid.uuid4()), "label": "Synthetic Flat A", **extra}
    )


async def test_enrollment_preserves_tenant_flags_rotates_cookie_and_revokes_other_devices(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await verified_account(auth_env, first)
        assert (await login(second, payload, remember=True)).status_code == 200
        before = dict(first.cookies)
        result = await enable(first)
        assert result.status_code == 200 and result.json()["roles"] == ["landlord", "tenant"]
        assert result.json()["email_verified"] is True and result.json()["phone_verified"] is False
        assert (
            dict(first.cookies) != before and "max-age" not in result.headers["set-cookie"].lower()
        )
        assert (await second.get("/api/v1/auth/me")).status_code == 401
        assert (await first.get(ROOT)).status_code == 200
        assert (await enable(first)).status_code == 409
        async with auth_env.engine.connect() as connection:
            assert (
                await connection.scalar(select(func.count()).select_from(LandlordActivation)) == 1
            )
            assert set((await connection.execute(select(UserRole.role))).scalars()) == {
                "tenant",
                "landlord",
            }
            assert (
                await connection.scalar(
                    select(func.count())
                    .select_from(AuthSession)
                    .where(AuthSession.user_id.is_not(None), AuthSession.revoked_at.is_(None))
                )
                == 1
            )


async def test_enrollment_requires_verified_email_password_ack_and_no_privilege_fields(auth_env):
    async with auth_env.client() as client:
        payload = await register(client)
        assert (await login(client, payload)).status_code == 200
        assert (await enable(client)).status_code == 403
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(User).values(email_verified_at=datetime.now(UTC)))
        assert (await enable(client, password="Incorrect")).status_code == 400
        for fields in (
            {"acknowledgement": False},
            {"acknowledgement": 1},
            {"role": "administrator"},
            {"email_verified": True},
        ):
            assert (await enable(client, **fields)).status_code == 422
        assert (await client.get(ROOT)).status_code == 403
        # Decision 210: the signed-in session is enough; no password is needed.
        enabled = await post(client, "landlord-enrollment", {"acknowledgement": True})
        assert enabled.status_code == 200, enabled.text


async def test_staff_and_mixed_staff_accounts_cannot_self_enroll_or_access_drafts(auth_env):
    payload = await provision(auth_env)
    async with auth_env.client() as staff:
        assert (await finish(staff, await setup(staff, payload))).status_code == 200
        assert (await enable(staff)).status_code == 403
        assert (await staff.get(ROOT)).status_code == 403
        assert (await create(staff)).status_code == 403
        async with auth_env.engine.begin() as connection:
            user_id = await connection.scalar(select(User.id))
            await connection.execute(
                UserRole.__table__.insert().values(user_id=user_id, role="landlord")
            )
        # The role snapshot also invalidates the old staff session.
        assert (await staff.get(ROOT)).status_code == 401


async def test_private_draft_unknown_values_and_summary_exclude_address_and_audit_text(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        address = "99 Fictional Unit, Synthetic Street"
        result = await create(
            client, bedrooms=0, private_address=address, description="<script>synthetic</script>"
        )
        assert result.status_code == 200
        row = result.json()
        assert row["bedrooms"] == 0 and row["bathrooms"] is None and row["property_type"] is None
        assert row["state"] == "draft" and row["version"] == 1
        assert row["private_address"] == address
        assert not {"owner_id", "request_id", "creation_digest"} & set(row)
        summaries = await client.get(ROOT)
        assert set(summaries.json()["items"][0]) == {
            "id",
            "label",
            "state",
            "version",
            "updated_at",
        }
        assert address not in summaries.text and "no-store" in summaries.headers["cache-control"]
        events = await client.get(f"{ROOT}/{row['id']}/events")
        assert (
            events.status_code == 200
            and address not in events.text
            and "synthetic</script>" not in events.text
        )
        assert events.json()["items"][0]["action"] == "created"


async def test_unknown_and_other_owner_ids_are_indistinguishable_for_all_object_operations(
    auth_env,
):
    async with auth_env.client() as first, auth_env.client() as second:
        await landlord(auth_env, first)
        row = (await create(first, private_address="Private synthetic address")).json()
        await landlord(auth_env, second, "other@example.com")
        assert (await second.get(ROOT)).json()["items"] == []
        for property_id in (row["id"], str(uuid.uuid4())):
            assert (await second.get(f"{ROOT}/{property_id}")).status_code == 404
            assert (await second.get(f"{ROOT}/{property_id}/events")).status_code == 404
            assert (
                await write(second, f"/{property_id}", {"expected_version": 1, "label": "Stolen"})
            ).status_code == 404
            assert (
                await write(second, f"/{property_id}/archive", {"expected_version": 1})
            ).status_code == 404


async def test_idempotent_creation_replay_never_resets_edits_or_resurrects_archive(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        body = {"request_id": str(uuid.uuid4()), "label": "Original Label"}
        row = (await write(client, body=body)).json()
        assert (await write(client, body=body)).json()["id"] == row["id"]
        assert (await write(client, body={**body, "label": "Different"})).status_code == 409
        assert (
            await write(client, f"/{row['id']}", {"expected_version": 1, "label": "Updated Label"})
        ).status_code == 200
        assert (await write(client, body=body)).json()["label"] == "Updated Label"
        assert (
            await write(client, f"/{row['id']}/archive", {"expected_version": 2})
        ).status_code == 200
        replay = await write(client, body=body)
        assert replay.json()["state"] == "archived" and replay.json()["version"] == 3
        assert len((await client.get(ROOT)).json()["items"]) == 1


async def test_concurrent_creation_and_versioned_updates_have_one_record_and_one_winner(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload = await landlord(auth_env, first)
        assert (await login(second, payload)).status_code == 200
        tokens = await asyncio.gather(csrf(first), csrf(second))
        body = {"request_id": str(uuid.uuid4()), "label": "Concurrent synthetic unit"}
        results = await asyncio.wait_for(
            asyncio.gather(
                *[
                    client.post(ROOT, json=body, headers={"X-CSRF-Token": token})
                    for client, token in zip((first, second), tokens, strict=True)
                ]
            ),
            timeout=30,
        )
        assert [r.status_code for r in results] == [200, 200]
        assert results[0].json()["id"] == results[1].json()["id"]
        property_id = results[0].json()["id"]
        results = await asyncio.wait_for(
            asyncio.gather(
                *[
                    client.post(
                        f"{ROOT}/{property_id}",
                        json={"expected_version": 1, "label": label},
                        headers={"X-CSRF-Token": token},
                    )
                    for client, token, label in zip(
                        (first, second), tokens, ("First edit", "Second edit"), strict=True
                    )
                ]
            ),
            timeout=30,
        )
        assert sorted(r.status_code for r in results) == [200, 409]
        assert len((await first.get(f"{ROOT}/{property_id}/events")).json()["items"]) == 2


async def test_stale_edits_and_archived_records_cannot_be_changed(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        row = (await create(client)).json()
        assert (
            await write(client, f"/{row['id']}/archive", {"expected_version": 2})
        ).status_code == 409
        assert (
            await write(client, f"/{row['id']}/archive", {"expected_version": 1})
        ).status_code == 200
        assert (
            await write(client, f"/{row['id']}", {"expected_version": 2, "label": "Reopen"})
        ).status_code == 409
        assert (
            await write(client, f"/{row['id']}/archive", {"expected_version": 2})
        ).status_code == 409


async def test_closure_archives_drafts_and_revokes_access_atomically(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        row = (await create(client)).json()
        assert (
            await post(client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 202
        assert (await client.get(f"{ROOT}/{row['id']}")).status_code == 401
        async with auth_env.engine.connect() as connection:
            record = (
                await connection.execute(
                    select(Property.state, Property.version, Property.archived_at)
                )
            ).one()
            assert (
                record.state == "archived"
                and record.version == 2
                and record.archived_at is not None
            )
            assert set((await connection.execute(select(PropertyEvent.action))).scalars()) == {
                "created",
                "archived",
            }


async def test_suspension_and_role_removal_block_existing_property_sessions(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        row = (await create(client)).json()
        async with auth_env.engine.begin() as connection:
            await connection.execute(update(User).values(status="suspended"))
        assert (await client.get(f"{ROOT}/{row['id']}")).status_code == 401
        assert (await create(client)).status_code in (401, 403)


async def test_property_limits_are_durable_and_record_cap_is_serialized(auth_env):
    async with auth_env.client(property_record_limit=1, property_write_limit=2) as client:
        await landlord(auth_env, client)
        assert (await create(client)).status_code == 200
        assert (await create(client)).status_code == 409
        cookies = dict(client.cookies)
    async with auth_env.client(property_record_limit=1, property_write_limit=2) as client:
        client.cookies.update(cookies)
        result = await create(client)
        assert result.status_code == 429 and "retry-after" in result.headers


async def test_onboarding_password_limit_survives_application_restart(auth_env):
    async with auth_env.client(landlord_enroll_account_limit=1) as client:
        await verified_account(auth_env, client)
        assert (await enable(client, password="Wrong")).status_code == 400
        cookies = dict(client.cookies)
    async with auth_env.client(landlord_enroll_account_limit=1) as client:
        client.cookies.update(cookies)
        assert (await enable(client)).status_code == 429


async def test_private_prefix_origin_csrf_body_and_injected_fields_are_guarded(auth_env):
    async with auth_env.client() as client:
        assert (await client.get(ROOT)).status_code == 401
        await landlord(auth_env, client)
        body = {"request_id": str(uuid.uuid4()), "label": "Synthetic"}
        assert (await client.post(ROOT, json=body)).status_code == 403
        token = await csrf(client)
        assert (
            await client.post(
                ROOT, json=body, headers={"X-CSRF-Token": token, "Origin": "https://evil.invalid"}
            )
        ).status_code == 403
        assert (
            await client.post(
                ROOT, content="{}", headers={"X-CSRF-Token": token, "Content-Type": "text/plain"}
            )
        ).status_code == 415
        assert (
            await client.post(ROOT, json={"label": "x" * 17000}, headers={"X-CSRF-Token": token})
        ).status_code == 413
        for fields in (
            {"owner_id": str(uuid.uuid4())},
            {"state": "approved"},
            {"version": 10},
            {"bedrooms": True},
            {"bedrooms": -1},
            {"private_address": "x" * 501},
            {"label": "  "},
        ):
            assert (await create(client, **fields)).status_code == 422
        assert (await client.get(ROOT, params={"page_size": 101})).status_code == 422
        assert (await client.get("/api/v1/rentals")).status_code == 404


async def test_failure_rolls_back_flushed_draft_and_one_connection_pool_works(
    auth_env, monkeypatch
):
    def single_connection(settings):
        return create_async_engine(
            settings.database_url.get_secret_value(), pool_size=1, max_overflow=0, pool_timeout=0.2
        )

    monkeypatch.setattr("app.main.create_database_engine", single_connection)
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        from app.api.property import event as original

        def unavailable(*args):
            raise SQLAlchemyError("synthetic failure")

        monkeypatch.setattr("app.api.property.event", unavailable)
        assert (await create(client)).status_code == 503
        assert (await client.get(ROOT)).json()["items"] == []
        monkeypatch.setattr("app.api.property.event", original)
        assert (await create(client)).status_code == 200


async def test_database_constraints_and_migration_roundtrip_drift(auth_env):
    async with auth_env.client() as client:
        await landlord(auth_env, client)
        row = (await create(client)).json()
        async with auth_env.engine.begin() as connection:
            for values in (
                {"state": "approved"},
                {"bedrooms": -1},
                {"state": "archived"},
                {"version": 0},
            ):
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(update(Property).values(**values))
        assert (await client.get(f"{ROOT}/{row['id']}")).status_code == 200
    await migrate(auth_env.database_url, "downgrade", "0006_account_lifecycle")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")


async def test_concurrent_onboarding_and_distinct_creates_respect_account_locks(auth_env):
    async with (
        auth_env.client(property_record_limit=1) as first,
        auth_env.client(property_record_limit=1) as second,
    ):
        payload = await verified_account(auth_env, first)
        assert (await login(second, payload)).status_code == 200
        tokens = await asyncio.gather(csrf(first), csrf(second))
        results = await asyncio.wait_for(
            asyncio.gather(
                *[
                    client.post(
                        "/api/v1/auth/landlord-enrollment",
                        json={"password": PASSWORD, "acknowledgement": True},
                        headers={"X-CSRF-Token": token},
                    )
                    for client, token in zip((first, second), tokens, strict=True)
                ]
            ),
            timeout=30,
        )
        assert sorted(result.status_code for result in results) == [200, 403]
        winner = first if results[0].status_code == 200 else second
        loser = second if winner is first else first
        assert (await login(loser, payload)).status_code == 200
        tokens = await asyncio.gather(csrf(first), csrf(second))
        results = await asyncio.wait_for(
            asyncio.gather(
                *[
                    client.post(
                        ROOT,
                        json={"request_id": str(uuid.uuid4()), "label": "Synthetic limited unit"},
                        headers={"X-CSRF-Token": token},
                    )
                    for client, token in zip((first, second), tokens, strict=True)
                ]
            ),
            timeout=30,
        )
        assert sorted(result.status_code for result in results) == [200, 409]


async def test_failed_enrollment_and_closure_leave_roles_sessions_and_drafts_unchanged(
    auth_env, monkeypatch
):
    from app.api.property import revoke_account_credentials as original

    async def unavailable(*args):
        raise SQLAlchemyError("synthetic failure")

    async with auth_env.client() as client:
        await verified_account(auth_env, client)
        monkeypatch.setattr("app.api.property.revoke_account_credentials", unavailable)
        assert (await enable(client)).status_code == 503
        assert (await client.get("/api/v1/auth/me")).json()["roles"] == ["tenant"]
        async with auth_env.engine.connect() as connection:
            assert (
                await connection.scalar(select(func.count()).select_from(LandlordActivation)) == 0
            )
        monkeypatch.setattr("app.api.property.revoke_account_credentials", original)
        assert (await enable(client)).status_code == 200
        row = (await create(client)).json()
        monkeypatch.setattr("app.api.lifecycle.revoke_account_credentials", unavailable)
        assert (
            await post(client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 503
        result = (await client.get(f"{ROOT}/{row['id']}")).json()
        assert result["state"] == "draft" and result["version"] == 1
        assert len((await client.get(f"{ROOT}/{row['id']}/events")).json()["items"]) == 1
