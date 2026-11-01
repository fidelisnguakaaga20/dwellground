import asyncio
import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSessionTransaction

from app.integrations.media_scanner import MediaFailure
from app.models.auth import User
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.services.media import claim_job, finish_job, run_one
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_mfa import finish, provision, setup
from tests.auth.test_photo import files, prepare, upload
from tests.auth.test_property import ROOT, create, landlord, write
from tests.media_scanner_fixture import synthetic_scanner
from tests.photo_fixtures import picture

pytestmark = pytest.mark.integration


def runtime(client):
    state = client._transport.app.state
    return state.session_factory, state.settings


async def row(auth_env):
    async with auth_env.engine.connect() as connection:
        return (await connection.execute(select(MediaJob))).one()


async def test_job_is_transactional_idempotent_and_default_scanner_fails_closed(auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)
        key = uuid.uuid4()
        photo = (await upload(client, parent, request_id=key)).json()
        assert photo["processing"]["status"] == "pending"
        assert (await upload(client, parent, request_id=key)).json() == photo
        assert await run_one(*runtime(client))
        job = await row(auth_env)
        assert job.status == "blocked" and job.error_code == "scanner_unconfigured"
        assert job.attempts == 1 and job.lease_token is None
        assert not list((auth_env.mailbox / "derivatives").glob("*"))
        assert (
            await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
        ).status_code == 404
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(func.count()).select_from(MediaJob)) == 1


async def test_failed_upload_cannot_leave_a_durable_job_or_file(auth_env, monkeypatch):
    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)

        def fail(*args):
            raise SQLAlchemyError("Synthetic post-write failure")

        monkeypatch.setattr("app.api.photo.record_event", fail)
        assert (await upload(client, parent)).status_code == 503
        assert files(auth_env) == []
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(func.count()).select_from(MediaJob)) == 0


async def test_lost_commit_acknowledgement_preserves_file_and_retry_returns_same_record(
    auth_env, monkeypatch
):
    original = AsyncSessionTransaction.__aexit__
    triggered = False

    async def lost_acknowledgement(transaction, *args):
        nonlocal triggered
        is_upload = any(
            isinstance(record, PropertyPhoto)
            for record in transaction.session.identity_map.values()
        )
        result = await original(transaction, *args)
        if is_upload and not triggered:
            triggered = True
            raise SQLAlchemyError("Synthetic lost commit acknowledgement")
        return result

    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)
        monkeypatch.setattr(AsyncSessionTransaction, "__aexit__", lost_acknowledgement)
        key = uuid.uuid4()
        assert (await upload(client, parent, request_id=key)).status_code == 503
        assert triggered and len(files(auth_env)) == 1
        replay = await upload(client, parent, request_id=key)
        assert replay.status_code == 200 and replay.json()["processing"]["status"] == "pending"
        assert len(files(auth_env)) == 1
        async with auth_env.engine.connect() as connection:
            assert await connection.scalar(select(func.count()).select_from(PropertyPhoto)) == 1
            assert await connection.scalar(select(func.count()).select_from(MediaJob)) == 1


async def test_concurrent_claim_and_expired_lease_recovery_reject_stale_worker(auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)
        await upload(client, parent)
        factory, settings = runtime(client)
        results = await asyncio.gather(claim_job(factory), claim_job(factory))
        claims = [claim for claim in results if claim is not None]
        assert len(claims) == 1
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(MediaJob).values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
            )
        replacement = await claim_job(factory)
        assert replacement is not None and replacement.token != claims[0].token
        assert not await finish_job(
            factory, settings, claims[0], failure=MediaFailure("scanner_unavailable")
        )
        job = await row(auth_env)
        assert (
            job.status == "running" and job.attempts == 2 and job.lease_token == replacement.token
        )
        await finish_job(
            factory,
            settings,
            replacement,
            failure=MediaFailure("scanner_unconfigured", blocked=True),
        )
        assert (await row(auth_env)).status == "blocked"


async def test_provider_failure_has_backoff_and_finite_attempts(auth_env, monkeypatch):
    def unavailable(*args):
        raise MediaFailure("scanner_unavailable")

    monkeypatch.setattr("app.services.media.scan_bytes", unavailable)
    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)
        photo = (await upload(client, parent)).json()
        for attempt in range(1, 6):
            assert await run_one(*runtime(client))
            job = await row(auth_env)
            assert job.attempts == attempt and job.lease_token is None
            assert job.status == ("failed" if attempt == 5 else "retry")
            assert job.available_at > datetime.now(UTC)
            assert await claim_job(runtime(client)[0]) is None
            if attempt < 5:
                async with auth_env.engine.begin() as connection:
                    await connection.execute(
                        update(MediaJob).values(
                            available_at=datetime.now(UTC) - timedelta(seconds=1)
                        )
                    )
        assert (
            await write(
                client, f"/{parent}/photos/{photo['id']}/retry", {"expected_version": job.version}
            )
        ).status_code == 409


async def test_expired_final_attempt_becomes_failed_without_restarting_scan(auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)
        await upload(client, parent)
        factory, _ = runtime(client)
        await claim_job(factory)
        async with auth_env.engine.begin() as connection:
            await connection.execute(
                update(MediaJob).values(
                    attempts=5, lease_until=datetime.now(UTC) - timedelta(seconds=1)
                )
            )
        assert await claim_job(factory) is None
        job = await row(auth_env)
        assert (
            job.status == "failed"
            and job.error_code == "attempts_exhausted"
            and job.lease_token is None
        )


async def test_owner_retry_is_versioned_and_cannot_override_scan_or_set_fields(auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)
        photo = (await upload(client, parent)).json()
        await run_one(*runtime(client))
        job = await row(auth_env)
        path = f"/{parent}/photos/{photo['id']}/retry"
        assert (
            await write(client, path, {"expected_version": job.version, "status": "ready"})
        ).status_code == 422
        assert (await write(client, path, {"expected_version": True})).status_code == 422
        assert (await write(client, path, {"expected_version": job.version})).json()["processing"][
            "status"
        ] == "pending"
        assert (await write(client, path, {"expected_version": job.version})).status_code == 409
        token = await csrf(client)
        assert (
            await client.post(
                ROOT + path,
                json={"expected_version": job.version},
                headers={"Origin": "https://evil.invalid", "X-CSRF-Token": token},
            )
        ).status_code == 403
        assert (
            await client.post(ROOT + path, json={"expected_version": job.version})
        ).status_code == 403


async def test_scanned_private_preview_strips_metadata_and_never_serves_original(auth_env):
    metadata = PngInfo()
    metadata.add_text("Comment", "Synthetic private location")
    content = picture(pnginfo=metadata)
    with synthetic_scanner() as (port, scanned):
        async with auth_env.client(media_scanner="clamav", media_clamav_port=port) as client:
            _, parent = await prepare(auth_env, client)
            photo = (await upload(client, parent, content)).json()
            assert await run_one(*runtime(client))
            job = await row(auth_env)
            assert job.status == "ready" and scanned == [content]
            response = await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
            assert response.status_code == 200 and response.headers["content-type"] == "image/webp"
            assert "no-store" in response.headers["cache-control"]
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["cross-origin-resource-policy"] == "same-origin"
            assert b"Synthetic private location" not in response.content
            with Image.open(io.BytesIO(response.content)) as image:
                assert image.format == "WEBP" and not image.getexif()
            assert files(auth_env)[0].read_bytes() == content
            assert (await client.get(f"{ROOT}/{parent}/photos/{photo['id']}")).status_code == 404
            assert (await client.get("/api/v1/rentals")).status_code == 404


async def test_preview_and_retry_deny_other_properties_owners_guests_tenants_and_staff(auth_env):
    staff_payload = await provision(auth_env)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(media_scanner="clamav", media_clamav_port=port) as owner,
            auth_env.client() as other,
            auth_env.client() as guest,
        ):
            _, parent = await prepare(auth_env, owner)
            photo = (await upload(owner, parent)).json()
            await run_one(*runtime(owner))
            second_parent = (await create(owner)).json()["id"]
            suffix = f"/photos/{photo['id']}"
            assert (await owner.get(f"{ROOT}/{second_parent}{suffix}/preview")).status_code == 404
            assert (await guest.get(f"{ROOT}/{parent}{suffix}/preview")).status_code == 401
            tenant = await register(guest, "media-tenant@example.com")
            await login(guest, tenant)
            assert (await guest.get(f"{ROOT}/{parent}{suffix}/preview")).status_code == 403
            assert (
                await write(guest, f"/{parent}{suffix}/retry", {"expected_version": 1})
            ).status_code == 403
            await landlord(auth_env, other, "media-other@example.com")
            for target in (parent, uuid.uuid4()):
                assert (await other.get(f"{ROOT}/{target}{suffix}/preview")).status_code == 404
                assert (
                    await write(other, f"/{target}{suffix}/retry", {"expected_version": 1})
                ).status_code == 404
            async with auth_env.client() as staff:
                await finish(staff, await setup(staff, staff_payload))
                assert (await staff.get(f"{ROOT}/{parent}{suffix}/preview")).status_code == 403
                assert (
                    await write(staff, f"/{parent}{suffix}/retry", {"expected_version": 1})
                ).status_code == 403


@pytest.mark.parametrize("change", ["remove", "archive", "closure", "suspend"])
async def test_inflight_conversion_cannot_override_withdrawal_or_suspension(
    change, auth_env, monkeypatch
):
    from app.services.media import convert_bytes

    entered, proceed = asyncio.Event(), asyncio.Event()

    async def paused(*args):
        entered.set()
        await proceed.wait()
        return await convert_bytes(*args)

    monkeypatch.setattr("app.services.media.convert_bytes", paused)
    with synthetic_scanner() as (port, _):
        async with auth_env.client(media_scanner="clamav", media_clamav_port=port) as client:
            _, parent = await prepare(auth_env, client)
            photo = (await upload(client, parent)).json()
            task = asyncio.create_task(run_one(*runtime(client)))
            try:
                await asyncio.wait_for(entered.wait(), 10)
                if change == "remove":
                    assert (
                        await write(
                            client,
                            f"/{parent}/photos/{photo['id']}/remove",
                            {"expected_version": 1},
                        )
                    ).status_code == 200
                elif change == "archive":
                    assert (
                        await write(client, f"/{parent}/archive", {"expected_version": 1})
                    ).status_code == 200
                elif change == "closure":
                    assert (
                        await post(
                            client,
                            "closure-request",
                            {"password": PASSWORD, "confirmation": "CLOSE"},
                        )
                    ).status_code == 202
                else:
                    async with auth_env.engine.begin() as connection:
                        await connection.execute(update(User).values(status="suspended"))
            finally:
                proceed.set()
                await asyncio.wait_for(task, 20)
            assert (await row(auth_env)).status == (
                "blocked" if change == "suspend" else "cancelled"
            )
            assert list((auth_env.mailbox / "derivatives").glob("*.webp")) == []
            assert (
                await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
            ).status_code in {401, 404}


@pytest.mark.parametrize("change", ["missing", "changed"])
async def test_missing_or_changed_original_fails_closed(change, auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)
        photo = (await upload(client, parent)).json()
        path = files(auth_env)[0]
        if change == "missing":
            path.unlink()
        else:
            path.write_bytes(b"synthetic changed bytes")
        await run_one(*runtime(client))
        job = await row(auth_env)
        assert job.status == "failed" and job.error_code == (
            "source_missing" if change == "missing" else "source_changed"
        )
        assert (
            await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
        ).status_code == 404


async def test_scanner_rejection_cannot_be_retried_or_previewed(auth_env):
    with synthetic_scanner(reply=lambda content: b"stream: Synthetic-Test FOUND\0") as (port, _):
        async with auth_env.client(media_scanner="clamav", media_clamav_port=port) as client:
            _, parent = await prepare(auth_env, client)
            photo = (await upload(client, parent)).json()
            await run_one(*runtime(client))
            job = await row(auth_env)
            assert job.status == "rejected" and job.derivative_key is None
            assert (
                await write(
                    client,
                    f"/{parent}/photos/{photo['id']}/retry",
                    {"expected_version": job.version},
                )
            ).status_code == 409
            assert (
                await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
            ).status_code == 404


async def test_corrupt_derivative_returns_safe_unavailable_response(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(media_scanner="clamav", media_clamav_port=port) as client:
            _, parent = await prepare(auth_env, client)
            photo = (await upload(client, parent)).json()
            await run_one(*runtime(client))
            path = next((auth_env.mailbox / "derivatives").glob("*.webp"))
            path.write_bytes(b"synthetic corrupt derivative")
            response = await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
            assert response.status_code == 503 and "synthetic corrupt" not in response.text


async def test_removed_ready_preview_is_inaccessible_and_retained_bytes_still_count(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(media_scanner="clamav", media_clamav_port=port) as client:
            _, parent = await prepare(auth_env, client)
            photo = (await upload(client, parent)).json()
            await run_one(*runtime(client))
            job = await row(auth_env)
            _, settings = runtime(client)
            settings.photo_retained_bytes_limit = len(picture()) + job.derivative_bytes
            result = await write(
                client, f"/{parent}/photos/{photo['id']}/remove", {"expected_version": 1}
            )
            assert result.status_code == 200
            assert result.json()["processing"]["status"] == "cancelled"
            assert not result.json()["processing"]["preview_available"]
            assert (await row(auth_env)).derivative_key == job.derivative_key
            assert (
                await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
            ).status_code == 404
            assert len(list((auth_env.mailbox / "derivatives").glob("*.webp"))) == 1
            assert (await upload(client, parent)).status_code == 409


async def test_lost_worker_commit_acknowledgement_does_not_delete_ready_derivative(
    auth_env, monkeypatch
):
    from app.services.media import finish_job as original

    async def lost_acknowledgement(*args, **kwargs):
        result = await original(*args, **kwargs)
        if result:
            raise SQLAlchemyError("Synthetic lost worker commit acknowledgement")
        return result

    monkeypatch.setattr("app.services.media.finish_job", lost_acknowledgement)
    with synthetic_scanner() as (port, _):
        async with auth_env.client(media_scanner="clamav", media_clamav_port=port) as client:
            _, parent = await prepare(auth_env, client)
            photo = (await upload(client, parent)).json()
            with pytest.raises(SQLAlchemyError):
                await run_one(*runtime(client))
            assert (await row(auth_env)).status == "ready"
            assert (
                await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
            ).status_code == 200
            assert await claim_job(runtime(client)[0]) is None


async def test_derivative_retention_limit_cannot_be_bypassed_by_worker(auth_env):
    with synthetic_scanner() as (port, _):
        async with auth_env.client(
            media_scanner="clamav",
            media_clamav_port=port,
            photo_retained_bytes_limit=len(picture()),
        ) as client:
            _, parent = await prepare(auth_env, client)
            await upload(client, parent)
            await run_one(*runtime(client))
            job = await row(auth_env)
            assert job.status == "failed" and job.error_code == "retention_limit"
            assert list((auth_env.mailbox / "derivatives").glob("*.webp")) == []


async def test_conversion_failure_retries_without_leaving_a_servable_partial_file(
    auth_env, monkeypatch
):
    async def broken(settings, content, output):
        output.write_bytes(b"synthetic incomplete image")
        raise TimeoutError

    monkeypatch.setattr("app.services.media.convert_bytes", broken)
    with synthetic_scanner() as (port, _):
        async with auth_env.client(media_scanner="clamav", media_clamav_port=port) as client:
            _, parent = await prepare(auth_env, client)
            await upload(client, parent)
            await run_one(*runtime(client))
            assert (await row(auth_env)).status == "retry"
            assert list((auth_env.mailbox / "derivatives").glob("*.webp")) == []


async def test_media_constraints_and_selected_only_backfill_roundtrip(auth_env):
    async with auth_env.client() as client:
        _, parent = await prepare(auth_env, client)
        selected = (await upload(client, parent)).json()
        removed = (await upload(client, parent)).json()
        await write(client, f"/{parent}/photos/{removed['id']}/remove", {"expected_version": 1})
        async with auth_env.engine.begin() as connection:
            for values in (
                {"status": "public"},
                {"status": "running"},
                {"status": "ready"},
                {"attempts": 6},
                {"version": 0},
                {
                    "status": "ready",
                    "derivative_key": uuid.uuid4(),
                    "derivative_digest": "a" * 64,
                    "scanner_version": "synthetic",
                },
            ):
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(update(MediaJob).values(**values))
    await migrate(auth_env.database_url, "downgrade", "0009_photo_quarantine")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.engine.connect() as connection:
        jobs = (await connection.execute(select(MediaJob.photo_id, MediaJob.status))).all()
        assert jobs == [(uuid.UUID(selected["id"]), "pending")]
