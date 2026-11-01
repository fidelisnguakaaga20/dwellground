import asyncio
import uuid

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.visit_photo_access import VisitPhotoAccessEvent, VisitPhotoAccessGrant
from app.services import visit_photo_access as access
from app.services import visit_photo_render as render
from tests.auth.support import PASSWORD, csrf, migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_field_visit import mutate as appointment_decision
from tests.auth.test_field_visit import read as appointment_read
from tests.auth.test_media import runtime
from tests.auth.test_property import write
from tests.auth.test_review import act
from tests.auth.test_visit_photo import consent, view
from tests.auth.test_visit_photo_render import SETTINGS, prepared

pytestmark = pytest.mark.integration
OPTIONS = {**SETTINGS, "visit_photo_synthetic_access": True, "evidence_synthetic_access": True}
ROOT = "/api/v1/auth/visit-photo-access"


async def ready(auth_env, owner, admin, verifier, monkeypatch):
    parent, photo = await prepared(auth_env, owner, admin, verifier, monkeypatch)
    monkeypatch.setattr(access, "now", render.now)
    assert await render.run_one(*runtime(verifier))
    return parent, photo


async def listing(client, parent):
    return await client.get(f"{ROOT}/{parent}")


async def issue(client, parent):
    response = await listing(client, parent)
    assert response.status_code == 200, response.status_code
    body = response.json()
    assert len(body["items"]) == 1
    return await post(
        client,
        f"visit-photo-access/{parent}/grants",
        {
            "resource_id": body["items"][0]["id"],
            "expected_context": body["context_digest"],
        },
    )


async def read(client, grant):
    return await post(client, f"visit-photo-access/grants/{grant}/read", {})


async def revoke(client, grant):
    return await post(client, f"visit-photo-access/grants/{grant}/revoke", {})


async def state(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        grants = list(
            (
                await db.scalars(select(VisitPhotoAccessGrant).order_by(VisitPhotoAccessGrant.id))
            ).all()
        )
        events = list(
            (
                await db.scalars(
                    select(VisitPhotoAccessEvent).order_by(
                        VisitPhotoAccessEvent.created_at, VisitPhotoAccessEvent.sequence
                    )
                )
            ).all()
        )
        return grants, events


async def test_distinct_capability_and_default_false_guard(auth_env):
    for roles in (["administrator"], ["property_verifier"]):
        assert "visit_photos:read" in permissions_for(roles)
    for roles in (
        ["privileged_administrator"],
        ["field_reporter"],
        ["landlord"],
        ["founder_private"],
        ["administrator", "property_verifier"],
    ):
        assert "visit_photos:read" not in permissions_for(roles)
    async with (
        auth_env.client() as owner,
        auth_env.client() as admin,
        auth_env.client() as verifier,
    ):
        from tests.auth.test_field_visit import ready as assignment_ready

        parent = await assignment_ready(auth_env, owner, admin, verifier)
        assert (await listing(verifier, parent)).status_code == 503
        assert (await listing(admin, parent)).status_code == 503
        assert not (await state(auth_env))[0]


async def test_explicit_separate_session_grants_read_and_revoke(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
        auth_env.client(**OPTIONS) as guest,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        assert (await listing(guest, parent)).status_code == 401
        assert (await listing(owner, parent)).status_code == 403
        assert (await listing(verifier, uuid.uuid4())).status_code == 404
        choices = await listing(verifier, parent)
        assert choices.status_code == 200 and len(choices.json()["items"]) == 1
        assert not choices.json()["real_access_enabled"]
        assert "digest" not in str(choices.json()["items"]) and "example.com" not in choices.text
        grant = await issue(verifier, parent)
        assert grant.status_code == 200, grant.status_code
        grant_id = grant.json()["id"]
        result = await read(verifier, grant_id)
        assert result.status_code == 200 and result.content.startswith(b"RIFF")
        assert result.headers["content-type"] == "image/webp"
        assert result.headers["cache-control"] == "no-store, private"
        assert result.headers["referrer-policy"] == "no-referrer"
        assert result.headers["cross-origin-resource-policy"] == "same-origin"
        assert (await verifier.get(f"{ROOT}/grants/{grant_id}/read")).status_code == 405
        assert (await read(owner, grant_id)).status_code == 403
        assert (await read(admin, grant_id)).status_code == 404
        assert (
            await post(verifier, f"evidence-access/grants/{grant_id}/read", {})
        ).status_code == 404
        assert (
            await verifier.get(f"/api/v1/auth/evidence-access/{parent}/visit_evidence")
        ).status_code == 422
        assert (await revoke(verifier, grant_id)).status_code == 200
        assert (await read(verifier, grant_id)).status_code == 409
        assert (await revoke(verifier, grant_id)).status_code == 200
        admin_grant = await issue(admin, parent)
        assert admin_grant.status_code == 200
        assert (await read(admin, admin_grant.json()["id"])).status_code == 200
        async with AsyncSession(auth_env.engine) as db:
            assert await access.history_findings(db) == 0
        assert not (await view(owner, parent, True))["visit_completed"]
        assert not (await view(owner, parent, True))["publication_eligible"]


@pytest.mark.parametrize(
    "change", ["permission", "appointment", "duty", "review", "archive", "closure", "remove"]
)
async def test_lifecycle_revokes_grants_atomically_and_retains_sources(
    auth_env, monkeypatch, change
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, photo = await ready(auth_env, owner, admin, verifier, monkeypatch)
        issued = await issue(verifier, parent)
        assert issued.status_code == 200, issued.status_code
        grant = issued.json()["id"]
        if change == "permission":
            runtime(owner)[1].visit_photo_synthetic_access = False
            runtime(owner)[1].visit_photos_synthetic = False
            result = await consent(owner, parent, "withdrawn")
        elif change == "appointment":
            result = await appointment_decision(
                owner, parent, await appointment_read(owner, parent, True), True, action="cancelled"
            )
        elif change == "duty":
            result = await cancel(admin, parent)
        elif change == "review":
            result = await act(owner, parent, action="withdraw")
        elif change == "archive":
            result = await write(owner, f"/{parent}/archive", {"expected_version": 1})
        elif change == "closure":
            result = await post(
                owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
            )
        else:
            result = await verifier.post(
                f"/api/v1/auth/visit-photos/{parent}/{photo['id']}/remove",
                headers={"X-CSRF-Token": await csrf(verifier)},
                json={"expected_version": 1},
            )
        assert result.status_code in {200, 202}, result.status_code
        assert (await read(verifier, grant)).status_code in {404, 409}
        grants, events = await state(auth_env)
        assert len(grants) == 1 and grants[0].revoked_at is not None
        assert [e.action for e in events] == ["issued", "revoked"]
        assert len(list((auth_env.mailbox / "evidence-derivatives").glob("*.webp"))) == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await access.history_findings(db) == 0


async def test_expiry_read_limit_csrf_and_quota_independent_revocation(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        assert (await verifier.post(f"{ROOT}/grants/{grant}/read", json={})).status_code == 403
        monkeypatch.setattr(access, "MAX_READS", 1)
        assert (await read(verifier, grant)).status_code == 200
        assert (await read(verifier, grant)).status_code == 409
        runtime(verifier)[1].auth_admin_mutation_limit = 1
        runtime(verifier)[1].visit_photo_synthetic_access = False
        assert (await revoke(verifier, grant)).status_code == 200
        assert (await state(auth_env))[0][0].revoked_at is not None


async def test_tampered_history_and_downgrade_fail_closed(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        async with auth_env.engine.begin() as db:
            await db.execute(update(VisitPhotoAccessEvent).values(digest="a" * 64))
        assert (await read(verifier, grant)).status_code == 503
        async with AsyncSession(auth_env.engine) as db:
            assert await access.history_findings(db) > 0
        with pytest.raises(
            RuntimeError, match="Refusing to discard retained visit-photo access history"
        ):
            await migrate(auth_env.database_url, "downgrade", "0029_visit_photo_rasters")


async def test_concurrent_read_and_revoke_have_no_late_success(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        results = await asyncio.wait_for(
            asyncio.gather(read(verifier, grant), revoke(verifier, grant)), 30
        )
        assert results[0].status_code in {200, 409} and results[1].status_code == 200
        assert (await read(verifier, grant)).status_code == 409
