import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.auth import User
from app.models.evidence_access import EvidenceAccessEvent, EvidenceAccessGrant
from app.models.evidence_render import EvidenceDerivativePage
from app.services import evidence_access as access
from app.services import evidence_render, evidence_scan, media
from tests.auth.support import csrf, migrate, post
from tests.auth.test_assignment import assign, cancel, respond
from tests.auth.test_evidence import upload as upload_document
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_photo import upload as upload_photo
from tests.auth.test_property import write
from tests.auth.test_review import FIELDS, act, prepare_review
from tests.evidence_fixtures import pdf
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/evidence-access"
OPTIONS = {
    "evidence_synthetic_intake": True,
    "evidence_synthetic_access": True,
    "media_scanner": "clamav",
}


async def prepare(auth_env, owner, admin, verifier):
    _, parent = await prepare_review(auth_env, owner)
    photo = (await upload_photo(owner, parent)).json()
    assert await media.run_one(*runtime(owner))
    async with auth_env.client() as policy_admin:
        await administrator(
            auth_env, policy_admin, "policy@example.com", "privileged_administrator"
        )
        assert (await record(policy_admin, recorded_payload())).status_code == 200
    for purpose in ("identity", "letting_authority"):
        result = await upload_document(owner, parent, content=pdf(pages=2), purpose=purpose)
        assert result.status_code == 200
        assert await evidence_scan.run_one(*runtime(owner))
        assert await evidence_render.run_one(*runtime(owner))
    assert (await act(owner, parent)).status_code == 200
    await administrator(auth_env, admin, "review-admin@example.com")
    await administrator(auth_env, verifier, "reviewer@example.com", "property_verifier")
    verifier_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
    assert (await assign(admin, parent, verifier_id)).status_code == 200
    assert (await respond(verifier, parent)).status_code == 200
    return parent, photo


async def listing(client, parent, category="identity"):
    return await client.get(f"{ROOT}/{parent}/{category}")


async def issue(client, parent, category="identity"):
    result = await listing(client, parent, category)
    assert result.status_code == 200, result.status_code
    current = result.json()
    return await post(
        client,
        f"evidence-access/{parent}/{category}/grants",
        {"resource_id": current["items"][0]["id"], "expected_context": current["context_digest"]},
    )


async def read(client, grant):
    return await post(client, f"evidence-access/grants/{grant}/read", {})


async def test_distinct_permissions_do_not_inherit_from_policy_or_mixed_roles():
    for roles in (["administrator"], ["property_verifier"]):
        assert {"photo_review:read", "evidence:read"} <= permissions_for(roles)
    for roles in (
        ["privileged_administrator"],
        ["field_reporter"],
        ["landlord"],
        ["founder_private"],
        ["administrator", "property_verifier"],
    ):
        assert not {"photo_review:read", "evidence:read"} & permissions_for(roles)


@pytest.mark.parametrize("category", ["photo_review", "identity", "letting_authority"])
async def test_explicit_short_lived_session_bound_derivative_reads_and_revocation(
    auth_env, category
):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            choices = await listing(verifier, parent, category)
            assert choices.status_code == 200
            assert len(choices.json()["items"]) == (1 if category == "photo_review" else 2)
            assert [item["page"] for item in choices.json()["items"]] == (
                [1] if category == "photo_review" else [1, 2]
            )
            assert "example.com" not in choices.text and "digest" not in str(
                choices.json()["items"]
            )
            grant = (await issue(verifier, parent, category)).json()
            response = await read(verifier, grant["id"])
            assert response.status_code == 200 and response.content.startswith(b"RIFF")
            assert response.headers["content-type"] == "image/webp"
            assert response.headers["cache-control"] == "no-store, private"
            assert response.headers["referrer-policy"] == "no-referrer"
            assert response.headers["cross-origin-resource-policy"] == "same-origin"
            assert (await verifier.get(f"{ROOT}/grants/{grant['id']}/read")).status_code == 405
            assert (await read(admin, grant["id"])).status_code == 404
            assert (await read(owner, grant["id"])).status_code == 403
            assert (await read(verifier, str(uuid.uuid4()))).status_code == 404
            assert (
                await post(verifier, f"evidence-access/grants/{grant['id']}/revoke", {})
            ).status_code == 200
            assert (await read(verifier, grant["id"])).status_code == 409
            assert (
                await post(verifier, f"evidence-access/grants/{grant['id']}/revoke", {})
            ).status_code == 200
            own_admin = await issue(admin, parent, category)
            assert own_admin.status_code == 200
            assert (await read(admin, own_admin.json()["id"])).status_code == 200
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 0
                actions = (
                    await db.scalars(
                        select(EvidenceAccessEvent.action)
                        .where(EvidenceAccessEvent.grant_id == uuid.UUID(grant["id"]))
                        .order_by(EvidenceAccessEvent.sequence)
                    )
                ).all()
                assert actions == ["issued", "read", "revoked"]


@pytest.mark.parametrize(
    "change",
    ["property", "cancel", "remove", "policy", "disabled", "scanner", "expired", "suspended"],
)
async def test_existing_grants_fail_closed_after_context_and_runtime_changes(
    auth_env, monkeypatch, change
):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, photo = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            if change == "property":
                assert (
                    await write(
                        owner,
                        f"/{parent}",
                        {**FIELDS, "description": "Changed", "expected_version": 1},
                    )
                ).status_code == 200
            elif change == "cancel":
                assert (await cancel(admin, parent)).status_code == 200
            elif change == "remove":
                assert (
                    await write(
                        owner, f"/{parent}/photos/{photo['id']}/remove", {"expected_version": 1}
                    )
                ).status_code == 200
            elif change == "policy":
                async with auth_env.client():
                    # Existing policy actor is not re-provisioned; directly use retained
                    # policy writer service under its locked synthetic identity.
                    from app.models.evidence_policy import EvidencePolicyRevision
                    from app.schemas.evidence_policy import EvidencePolicySave
                    from app.services import evidence_policy

                    async with AsyncSession(auth_env.engine) as db, db.begin():
                        policy = await db.get(EvidencePolicyRevision, 1)
                        actor = await db.get(User, policy.actor_user_id, with_for_update=True)
                        await evidence_policy.save(
                            db,
                            actor,
                            EvidencePolicySave(
                                expected_version=1,
                                state="withdrawn",
                                withdrawal_reason="access_concern",
                            ),
                        )
            elif change in {"disabled", "scanner"}:
                _, settings = runtime(verifier)
                if change == "disabled":
                    settings.evidence_synthetic_access = False
                else:
                    settings.media_scanner = "unconfigured"
            elif change == "expired":
                monkeypatch.setattr(
                    access, "now", lambda: access.datetime.now(access.UTC) + timedelta(minutes=6)
                )
            else:
                async with auth_env.engine.begin() as db:
                    await db.execute(
                        update(User)
                        .where(User.email == "owner@example.com")
                        .values(status="suspended")
                    )
            response = await read(verifier, grant)
            assert response.status_code in {404, 409, 503}
            assert response.headers["cache-control"] == "no-store, private"
            assert not response.content.startswith(b"RIFF")
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 0


async def test_default_disabled_wrong_reviewer_csrf_and_session_replay(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
            auth_env.client() as default,
            auth_env.client(**OPTIONS) as other,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            await administrator(auth_env, default, "default@example.com", "property_verifier")
            assert (await listing(default, parent)).status_code == 503
            await administrator(auth_env, other, "other@example.com", "property_verifier")
            assert (await listing(other, parent)).status_code == 404
            grant = (await issue(verifier, parent)).json()["id"]
            url = f"{ROOT}/grants/{grant}/read"
            assert (await verifier.post(url, json={})).status_code == 403
            token = await csrf(verifier)
            assert (
                await verifier.post(
                    url,
                    json={},
                    headers={"X-CSRF-Token": token, "Origin": "https://outside.example"},
                )
            ).status_code == 403
            assert (
                await verifier.post(url, json={"original": True}, headers={"X-CSRF-Token": token})
            ).status_code == 422
            # Same actor, different valid session still cannot reuse a grant.
            async with AsyncSession(auth_env.engine) as db, db.begin():
                row = await db.get(EvidenceAccessGrant, uuid.UUID(grant))
                row.session_id = uuid.uuid4()
            assert (await read(verifier, grant)).status_code == 404


@pytest.mark.parametrize("change", ["bytes", "receipt", "history", "late_expiry"])
async def test_corruption_and_expiry_during_file_read_never_returns_bytes(
    auth_env, monkeypatch, change
):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            if change == "bytes":
                for path in (auth_env.mailbox / "evidence-derivatives").glob("*.webp"):
                    path.write_bytes(b"corrupt")
            elif change == "receipt":
                async with auth_env.engine.begin() as db:
                    await db.execute(update(EvidenceDerivativePage).values(content_digest="f" * 64))
            elif change == "history":
                async with auth_env.engine.begin() as db:
                    await db.execute(update(EvidenceAccessEvent).values(digest="f" * 64))
            else:
                original = access.read_image

                def late(item):
                    data = original(item)
                    monkeypatch.setattr(
                        access,
                        "now",
                        lambda: access.datetime.now(access.UTC) + timedelta(minutes=6),
                    )
                    return data

                monkeypatch.setattr(access, "read_image", late)
            response = await read(verifier, grant)
            assert response.status_code in {409, 503}
            async with AsyncSession(auth_env.engine) as db:
                assert (await access.history_findings(db)) == (1 if change == "history" else 0)
                assert "read" not in (await db.scalars(select(EvidenceAccessEvent.action))).all()


async def test_competing_reads_are_serialized_and_nonempty_audit_blocks_downgrade(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, _ = await prepare(auth_env, owner, admin, verifier)
            grant = (await issue(verifier, parent)).json()["id"]
            token = await csrf(verifier)
            responses = await asyncio.gather(
                *(
                    verifier.post(
                        f"{ROOT}/grants/{grant}/read", json={}, headers={"X-CSRF-Token": token}
                    )
                    for _ in range(2)
                )
            )
            assert [r.status_code for r in responses] == [200, 200]
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 0
                assert (
                    await db.scalars(
                        select(EvidenceAccessEvent.sequence).order_by(EvidenceAccessEvent.sequence)
                    )
                ).all() == [1, 2, 3]
            with pytest.raises(RuntimeError, match="Refusing to discard retained access history"):
                await migrate(auth_env.database_url, "downgrade", "0023_evidence_derivatives")
            await migrate(auth_env.database_url, "check")
