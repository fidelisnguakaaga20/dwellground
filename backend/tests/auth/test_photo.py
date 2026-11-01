import asyncio
import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.models.auth import User
from app.models.photo import PhotoEvent, PropertyPhoto
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_mfa import finish, provision, setup
from tests.auth.test_property import ROOT, create, landlord, write
from tests.photo_fixtures import picture

pytestmark = pytest.mark.integration


async def prepare(auth_env, client, email="photo-owner@example.com"):
    payload = await landlord(auth_env, client, email)
    parent = (await create(client)).json()
    return payload, parent["id"]


async def upload(client, property_id, content=None, request_id=None, **headers):
    token = await csrf(client)
    return await client.post(
        f"{ROOT}/{property_id}/photos/{request_id or uuid.uuid4()}/upload",
        content=picture() if content is None else content,
        headers={"X-CSRF-Token": token, "Content-Type": "application/octet-stream", **headers},
    )


def files(auth_env):
    return list((auth_env.mailbox / "photos").glob("*.quarantine"))


async def test_quarantine_metadata_only_no_raw_file_or_staff_public_route(auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        response = await upload(client, property_id, **{"X-Filename": "private-person-address.png"})
        assert response.status_code == 200
        row = response.json()
        assert row["state"] == "quarantined" and row["version"] == 1
        assert "no-store" in response.headers["cache-control"]
        assert response.headers["x-content-type-options"] == "nosniff"
        assert set(row) == {
            "id",
            "state",
            "version",
            "byte_size",
            "width",
            "height",
            "image_format",
            "created_at",
            "withdrawn_at",
            "processing",
        }
        assert files(auth_env)[0].read_bytes() == picture()
        listing = await client.get(f"{ROOT}/{property_id}/photos")
        assert listing.json()["items"] == [row] and listing.json()["current_count"] == 1
        assert "private-person" not in listing.text
        for path in (
            f"{ROOT}/{property_id}/photos/{row['id']}",
            f"/api/v1/media/{row['id']}",
            "/photo-quarantine/" + files(auth_env)[0].name,
        ):
            assert (await client.get(path)).status_code == 404


async def test_retries_are_idempotent_conflicting_content_cannot_overwrite_or_resurrect(auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        key = uuid.uuid4()
        original = (await upload(client, property_id, request_id=key)).json()
        assert (await upload(client, property_id, request_id=key)).json() == original
        assert (await upload(client, property_id, picture(color="red"), key)).status_code == 409
        suffix = f"/{property_id}/photos/{original['id']}/remove"
        removed = await write(client, suffix, {"expected_version": 1})
        assert removed.json()["state"] == "removed" and removed.json()["version"] == 2
        assert (await write(client, suffix, {"expected_version": 1})).status_code == 409
        replay = await upload(client, property_id, request_id=key)
        assert replay.json() == removed.json()
        assert len(files(auth_env)) == 1
        assert (await client.get(f"{ROOT}/{property_id}/photos")).json()["current_count"] == 0
        async with auth_env.engine.connect() as connection:
            assert (await connection.execute(select(PhotoEvent.action))).scalars().all() == [
                "uploaded",
                "removed",
            ]


async def test_guest_tenant_other_owner_and_staff_have_no_photo_bypass(auth_env):
    staff_payload = await provision(auth_env)
    async with auth_env.client() as owner, auth_env.client() as other, auth_env.client() as guest:
        _, property_id = await prepare(auth_env, owner)
        photo = (await upload(owner, property_id)).json()
        path = f"{ROOT}/{property_id}/photos"
        assert (await guest.get(path)).status_code == 401
        assert (await upload(guest, property_id)).status_code == 401
        tenant = await register(guest, "photo-tenant@example.com")
        assert (await login(guest, tenant)).status_code == 200
        assert (await guest.get(path)).status_code == 403
        assert (await upload(guest, property_id)).status_code == 403
        await landlord(auth_env, other, "photo-other@example.com")
        for target in (property_id, uuid.uuid4()):
            assert (await other.get(f"{ROOT}/{target}/photos")).status_code == 404
            assert (await upload(other, target)).status_code == 404
            assert (
                await write(
                    other, f"/{target}/photos/{photo['id']}/remove", {"expected_version": 1}
                )
            ).status_code == 404
        async with auth_env.client() as staff:
            assert (await finish(staff, await setup(staff, staff_payload))).status_code == 200
            assert (await staff.get(path)).status_code == 403
            assert (await upload(staff, property_id)).status_code == 403


async def test_upload_origin_csrf_type_and_json_body_guards(auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        path = f"{ROOT}/{property_id}/photos/{uuid.uuid4()}/upload"
        assert (
            await client.post(
                path, content=picture(), headers={"Content-Type": "application/octet-stream"}
            )
        ).status_code == 403
        assert (await upload(client, property_id, Origin="https://evil.invalid")).status_code == 403
        assert (
            await upload(client, property_id, **{"Sec-Fetch-Site": "cross-site"})
        ).status_code == 403
        assert (
            await upload(client, property_id, **{"Content-Type": "image/png"})
        ).status_code == 415
        assert (await upload(client, property_id, **{"Content-Length": "-1"})).status_code == 400
        assert (
            await upload(client, property_id, **{"Content-Length": "10485761"})
        ).status_code == 413
        assert (await upload(client, property_id, b"%PDF-not-an-image")).status_code == 422
        token = await csrf(client)
        assert (
            await client.post(
                ROOT,
                content=b"x" * 17000,
                headers={"Content-Type": "application/json", "X-CSRF-Token": token},
            )
        ).status_code == 413
        assert (
            await client.post(
                ROOT,
                content=picture(),
                headers={"Content-Type": "application/octet-stream", "X-CSRF-Token": token},
            )
        ).status_code == 415
        assert files(auth_env) == []


async def test_actual_stream_bound_does_not_trust_missing_content_length(auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)

        async def chunks():
            for _ in range(11):
                yield b"x" * (1024 * 1024)

        result = await upload(client, property_id, chunks())
        assert result.status_code == 413 and files(auth_env) == []


async def test_unauthorized_request_does_not_consume_upload_stream(auth_env):
    async with auth_env.client() as owner, auth_env.client() as guest:
        _, property_id = await prepare(auth_env, owner)

        async def unread():
            raise AssertionError("Unauthorized body was consumed")
            yield b"never"

        assert (await upload(guest, property_id, unread())).status_code == 401


async def test_busy_intake_rejects_before_reading_and_releases_capacity(auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        limiter = client._transport.app.state.photo_intake_limiter
        limiter.acquire_nowait()
        limiter.acquire_nowait()

        async def unread():
            raise AssertionError("Busy intake consumed a body")
            yield b"never"

        try:
            assert (await upload(client, property_id, unread())).status_code == 429
        finally:
            limiter.release()
            limiter.release()
        assert (await upload(client, property_id)).status_code == 200


@pytest.mark.parametrize("change", ["suspend", "archive"])
async def test_authorization_and_parent_state_are_rechecked_after_streaming(change, auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)

        async def changed_during_upload():
            data = picture()
            yield data[:10]
            if change == "suspend":
                async with auth_env.engine.begin() as connection:
                    await connection.execute(update(User).values(status="suspended"))
            else:
                assert (
                    await write(client, f"/{property_id}/archive", {"expected_version": 1})
                ).status_code == 200
            yield data[10:]

        response = await upload(client, property_id, changed_during_upload())
        # Re-checking a revoked session invalidates its session-bound CSRF proof.
        assert response.status_code == (403 if change == "suspend" else 409)
        assert files(auth_env) == []


async def test_concurrent_uploads_cannot_exceed_twelve_current_photos(auth_env):
    async with (
        auth_env.client(photo_upload_account_limit=100) as first,
        auth_env.client(photo_upload_account_limit=100) as second,
    ):
        payload, property_id = await prepare(auth_env, first)
        assert (await login(second, payload)).status_code == 200
        for _ in range(11):
            assert (await upload(first, property_id)).status_code == 200
        results = await asyncio.wait_for(
            asyncio.gather(upload(first, property_id), upload(second, property_id)), timeout=30
        )
        assert sorted(result.status_code for result in results) == [200, 409]
        assert (await first.get(f"{ROOT}/{property_id}/photos")).json()["current_count"] == 12
        assert len(files(auth_env)) == 12


async def test_concurrent_same_retry_key_creates_one_original_and_event(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        payload, property_id = await prepare(auth_env, first)
        assert (await login(second, payload)).status_code == 200
        key = uuid.uuid4()
        results = await asyncio.wait_for(
            asyncio.gather(
                upload(first, property_id, request_id=key),
                upload(second, property_id, request_id=key),
            ),
            timeout=30,
        )
        assert [result.status_code for result in results] == [200, 200]
        assert results[0].json() == results[1].json() and len(files(auth_env)) == 1
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(func.count()).select_from(PhotoEvent)) == 1


async def test_retention_counts_removed_photos_and_other_properties(auth_env):
    async with auth_env.client(photo_retained_bytes_limit=len(picture())) as client:
        _, property_id = await prepare(auth_env, client)
        row = (await upload(client, property_id)).json()
        assert (
            await write(
                client, f"/{property_id}/photos/{row['id']}/remove", {"expected_version": 1}
            )
        ).status_code == 200
        other_property = (await create(client)).json()["id"]
        assert (await upload(client, other_property)).status_code == 409
        assert (await upload(client, property_id)).status_code == 409
        assert len(files(auth_env)) == 1


async def test_lifetime_limit_is_enforced_even_after_removal(auth_env, monkeypatch):
    monkeypatch.setattr("app.api.photo.MAX_LIFETIME_PHOTOS", 1)
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        row = (await upload(client, property_id)).json()
        assert (
            await write(
                client, f"/{property_id}/photos/{row['id']}/remove", {"expected_version": 1}
            )
        ).status_code == 200
        assert (await upload(client, property_id)).status_code == 409


async def test_failed_image_attempts_consume_durable_quota_across_restart(auth_env, monkeypatch):
    def single_connection(settings):
        return create_async_engine(
            settings.database_url.get_secret_value(), pool_size=1, max_overflow=0, pool_timeout=0.2
        )

    monkeypatch.setattr("app.main.create_database_engine", single_connection)
    async with auth_env.client(photo_upload_account_limit=1) as client:
        _, property_id = await prepare(auth_env, client)
        assert (await upload(client, property_id, b"invalid")).status_code == 422
        cookies = dict(client.cookies)
    async with auth_env.client(photo_upload_account_limit=1) as client:
        client.cookies.update(cookies)
        response = await upload(client, property_id)
        assert response.status_code == 429 and "retry-after" in response.headers
        assert files(auth_env) == []


@pytest.mark.parametrize("action", ["archive", "closure"])
async def test_archive_and_closure_withdraw_quarantined_photos_atomically(action, auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        row = (await upload(client, property_id)).json()
        if action == "archive":
            assert (
                await write(client, f"/{property_id}/archive", {"expected_version": 1})
            ).status_code == 200
            assert (await upload(client, property_id)).status_code == 409
            assert (
                await write(
                    client, f"/{property_id}/photos/{row['id']}/remove", {"expected_version": 2}
                )
            ).status_code == 409
        else:
            assert (
                await post(
                    client, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            ).status_code == 202
            assert (await client.get(f"{ROOT}/{property_id}/photos")).status_code == 401
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(PropertyPhoto.state)) == "withdrawn"
            assert (await connection.execute(select(PhotoEvent.action))).scalars().all() == [
                "uploaded",
                "withdrawn",
            ]
        assert len(files(auth_env)) == 1


async def test_write_failures_clean_files_and_roll_back_archive(auth_env, monkeypatch):
    from app.api.photo import record_event as original

    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)

        def unavailable(*args):
            raise SQLAlchemyError("Synthetic event failure")

        monkeypatch.setattr("app.api.photo.record_event", unavailable)
        assert (await upload(client, property_id)).status_code == 503
        assert files(auth_env) == []
        assert (await client.get(f"{ROOT}/{property_id}/photos")).json()["items"] == []
        monkeypatch.setattr("app.api.photo.record_event", original)
        row = (await upload(client, property_id)).json()
        monkeypatch.setattr("app.services.photo.record_event", unavailable)
        assert (
            await write(client, f"/{property_id}/archive", {"expected_version": 1})
        ).status_code == 503
        photos = (await client.get(f"{ROOT}/{property_id}/photos")).json()["items"]
        assert photos == [row]
        assert (await client.get(f"{ROOT}/{property_id}")).json()["state"] == "draft"


async def test_storage_failure_and_strict_removal_inputs_cannot_grant_access(auth_env, monkeypatch):
    from app.api.photo import store_original as original

    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)

        def unavailable(*args):
            raise OSError("Synthetic storage failure")

        monkeypatch.setattr("app.api.photo.store_original", unavailable)
        assert (await upload(client, property_id)).status_code == 503
        assert (await client.get(f"{ROOT}/{property_id}/photos")).json()["items"] == []
        monkeypatch.setattr("app.api.photo.store_original", original)
        row = (await upload(client, property_id)).json()
        for values in (
            {"expected_version": True},
            {"expected_version": 0},
            {"expected_version": 1, "state": "clean"},
        ):
            assert (
                await write(client, f"/{property_id}/photos/{row['id']}/remove", values)
            ).status_code == 422
        assert (
            await write(
                client, f"/{property_id}/photos/{uuid.uuid4()}/remove", {"expected_version": 1}
            )
        ).status_code == 404


async def test_photo_constraints_and_migration_roundtrip(auth_env):
    async with auth_env.client() as client:
        _, property_id = await prepare(auth_env, client)
        assert (await upload(client, property_id)).status_code == 200
        async with auth_env.engine.begin() as connection:
            for values in (
                {"state": "clean"},
                {"byte_size": 10485761},
                {"version": 0},
                {"width": 12001},
                {"image_format": "SVG"},
                {"state": "removed"},
            ):
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(update(PropertyPhoto).values(**values))
    await migrate(auth_env.database_url, "downgrade", "0008_rental_costs")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
