import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.visit_photo import (
    VisitPhoto,
    VisitPhotoConsentEvent,
    VisitPhotoEvent,
)
from app.services import field_visit
from app.services import visit_photo as photos
from tests.auth.support import PASSWORD, csrf, migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_field_visit import mutate as appointment_decision
from tests.auth.test_field_visit import propose, ready
from tests.auth.test_field_visit import read as appointment_read
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_property import write
from tests.auth.test_review import act
from tests.photo_fixtures import picture

pytestmark = pytest.mark.integration
OPTIONS = {
    "visit_photos_synthetic": True,
    "field_visits_synthetic": True,
    "evidence_synthetic_intake": True,
}
ROOT = "/api/v1/auth/visit-photos"


def path(parent, owner=False):
    return (
        f"/api/v1/landlord/properties/{parent}/visit-photo-consent" if owner else f"{ROOT}/{parent}"
    )


async def view(client, parent, owner=False):
    response = await client.get(path(parent, owner))
    assert response.status_code == 200, response.status_code
    return response.json()


async def consent(client, parent, action="permitted", current=None, **extra):
    current = current or await view(client, parent, True)
    return await client.post(
        path(parent, True),
        headers={"X-CSRF-Token": await csrf(client)},
        json={
            "expected_version": current["version"],
            "expected_visit_version": current["visit_version"],
            "expected_policy_version": current["policy_version"],
            "action": action,
            "acknowledgement": True,
            **extra,
        },
    )


async def prepare(auth_env, owner, admin, verifier, allow=True):
    async with auth_env.client() as policy:
        await administrator(
            auth_env, policy, "visit-photo-policy@example.com", "privileged_administrator"
        )
        assert (await record(policy, recorded_payload())).status_code == 200
    parent = await ready(auth_env, owner, admin, verifier)
    assert (await propose(verifier, parent)).status_code == 200
    assert (
        await appointment_decision(
            owner, parent, await appointment_read(owner, parent, True), True, action="consented"
        )
    ).status_code == 200
    if allow:
        assert (await consent(owner, parent)).status_code == 200
    return parent


async def active(verifier, parent, monkeypatch):
    value = await view(verifier, parent)
    timestamp = datetime.fromisoformat(value["starts_at"]) + timedelta(seconds=1)
    monkeypatch.setattr(photos, "now", lambda: timestamp)
    monkeypatch.setattr(field_visit, "utc_now", lambda: timestamp)
    return timestamp


async def upload(
    client, parent, current=None, request_id=None, content=None, attestation="confirmed"
):
    current = current or await view(client, parent)
    return await client.post(
        f"{ROOT}/{parent}/{current['version']}/{request_id or uuid.uuid4()}/upload",
        content=picture() if content is None else content,
        headers={
            "X-CSRF-Token": await csrf(client),
            "Content-Type": "application/octet-stream",
            "X-Visit-Photo-Attestation": attestation,
        },
    )


async def test_explicit_separate_consent_window_quarantine_retry_and_withdrawal(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier, allow=False)
        assert (await upload(verifier, parent)).status_code == 409
        assert (await consent(owner, parent, acknowledgement=False)).status_code == 409
        assert (await consent(owner, parent)).status_code == 200
        assert (await upload(verifier, parent)).status_code == 409
        await active(verifier, parent, monkeypatch)
        assert (await upload(verifier, parent, attestation="")).status_code == 409
        key = uuid.uuid4()
        response = await upload(verifier, parent, request_id=key)
        assert response.status_code == 200, response.status_code
        result = response.json()
        assert (
            result["state"] == "quarantined"
            and result["scan_state"] == "pending"
            and not result["file_access_enabled"]
        )
        assert (await upload(verifier, parent, request_id=key)).json()["id"] == result["id"]
        assert (
            await upload(verifier, parent, request_id=key, content=picture(color="red"))
        ).status_code == 409
        for private in (
            "owner@example.com",
            "verifier_id",
            "policy_digest",
            "private_address",
            "source_digest",
            "file_path",
        ):
            assert private not in str(await view(owner, parent, True))
        assert (await verifier.get(f"{ROOT}/{parent}/{result['id']}/read")).status_code == 404
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        assert (await upload(verifier, parent)).status_code == 409
        assert (await view(verifier, parent))["items"][0]["state"] == "withdrawn"
        assert len(list((auth_env.mailbox / "evidence").glob("*.quarantine"))) == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await photos.recovery_findings(db) == 0


async def test_default_mode_roles_mfa_and_csrf_do_not_grant_collection(auth_env):
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
        auth_env.client() as guest,
    ):
        parent = await ready(auth_env, owner, admin, verifier)
        assert not (await view(owner, parent, True))["synthetic_mode"]
        assert (await consent(owner, parent)).status_code == 503
        assert (await upload(verifier, parent)).status_code == 503
        assert (await guest.get(path(parent))).status_code == 401
        assert (await admin.get(path(parent))).status_code == 403
        assert (await owner.get(path(parent))).status_code == 403
        assert (await verifier.get(path(parent, True))).status_code == 403
        assert (await owner.get(path(uuid.uuid4(), True))).status_code == 404
        current = await view(owner, parent, True)
        assert (
            await owner.post(
                path(parent, True),
                json={
                    "expected_version": 0,
                    "expected_visit_version": current["visit_version"],
                    "expected_policy_version": 0,
                    "action": "permitted",
                },
            )
        ).status_code == 403


@pytest.mark.parametrize(
    "change", ["withdraw", "cancel", "archive", "closure", "appointment", "permission"]
)
async def test_lifecycle_withdraws_selections_but_retains_originals_and_sources(
    auth_env, monkeypatch, change
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        assert (await upload(verifier, parent)).status_code == 200
        if change == "withdraw":
            result = await act(owner, parent, action="withdraw")
        elif change == "cancel":
            result = await cancel(admin, parent)
        elif change == "archive":
            result = await write(owner, f"/{parent}/archive", {"expected_version": 1})
        elif change == "closure":
            result = await post(
                owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
            )
        elif change == "appointment":
            result = await appointment_decision(
                owner, parent, await appointment_read(owner, parent, True), True, action="cancelled"
            )
        else:
            runtime(owner)[1].visit_photos_synthetic = False
            runtime(owner)[1].property_write_limit = 1
            result = await consent(owner, parent, "withdrawn")
        assert result.status_code in {200, 202}, result.status_code
        async with AsyncSession(auth_env.engine) as db:
            assert await db.scalar(select(VisitPhoto.state)) == "withdrawn"
            assert await db.scalar(select(func.count()).select_from(VisitPhotoEvent)) == 2
            assert await photos.recovery_findings(db) == 0
        assert len(list((auth_env.mailbox / "evidence").glob("*.quarantine"))) == 1


async def test_competing_owner_decisions_are_versioned_and_stale_uploads_cannot_cross_consent(
    auth_env,
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier, allow=False)
        current = await view(owner, parent, True)
        token = await csrf(owner)
        body = {
            "expected_version": 0,
            "expected_visit_version": current["visit_version"],
            "expected_policy_version": current["policy_version"],
            "action": "permitted",
            "acknowledgement": True,
        }
        responses = await asyncio.wait_for(
            asyncio.gather(
                *(
                    owner.post(path(parent, True), json=body, headers={"X-CSRF-Token": token})
                    for _ in range(2)
                )
            ),
            30,
        )
        assert sorted(response.status_code for response in responses) == [200, 409]
        assert (await consent(owner, parent, current=current)).status_code == 409


@pytest.mark.parametrize("change", ["consent", "photo"])
async def test_corrupt_history_blocks_operations_and_recovery(auth_env, monkeypatch, change):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        assert (await upload(verifier, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(VisitPhotoConsentEvent if change == "consent" else VisitPhotoEvent).values(
                    digest="0" * 64
                )
            )
        assert (await verifier.get(path(parent))).status_code == 503
        async with AsyncSession(auth_env.engine) as db:
            assert await photos.recovery_findings(db) > 0


async def test_failed_original_write_rolls_back_and_downgrade_refuses_history(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await active(verifier, parent, monkeypatch)
        original = photos.append_photo

        async def fail(*args, **kwargs):
            await original(*args, **kwargs)
            raise SQLAlchemyError("Synthetic visit-photo failure")

        with monkeypatch.context() as failure:
            failure.setattr(photos, "append_photo", fail)
            assert (await upload(verifier, parent)).status_code == 503
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(VisitPhoto)) == 0
        assert list((auth_env.mailbox / "evidence").glob("*.quarantine")) == []
        assert (await upload(verifier, parent)).status_code == 200
        with pytest.raises(RuntimeError, match="Refusing to discard retained visit-photo history"):
            await migrate(auth_env.database_url, "downgrade", "0026_verifier_findings")
