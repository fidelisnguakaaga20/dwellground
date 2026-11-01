import asyncio
import uuid

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import ClientDisconnect

from app.models.evidence import EvidenceDocument, EvidenceEvent
from app.services import evidence
from app.services import media_recovery as recovery
from tests.auth.support import csrf
from tests.auth.test_evidence import files, prepare, upload
from tests.auth.test_media import runtime
from tests.auth.test_property import ROOT, write
from tests.evidence_fixtures import pdf

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("failure", ["disconnect", "unannounced_overflow"])
async def test_interrupted_or_unannounced_oversized_streams_release_capacity(auth_env, failure):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)

        async def stream():
            if failure == "disconnect":
                yield pdf()[:20]
                raise ClientDisconnect
            yield b"x" * (10 * 1024 * 1024)
            yield b"x"

        response = await owner.post(
            f"{ROOT}/{parent}/evidence/identity/{uuid.uuid4()}/upload",
            content=stream(),
            headers={"Content-Type": "application/octet-stream", "X-CSRF-Token": await csrf(owner)},
        )
        assert response.status_code == (400 if failure == "disconnect" else 413)
        assert not files(auth_env)
        assert (await upload(owner, parent)).status_code == 200


async def test_purpose_limit_and_retained_lifetime_limit_remain_after_removal(
    auth_env, monkeypatch
):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        first = (await upload(owner, parent)).json()
        second = (await upload(owner, parent)).json()
        assert (await upload(owner, parent)).status_code == 409
        assert (await upload(owner, parent, purpose="letting_authority")).status_code == 200
        monkeypatch.setattr(evidence, "MAX_RETAINED", 3)
        for row in (first, second):
            assert (
                await write(
                    owner, f"/{parent}/evidence/{row['id']}/remove", {"expected_version": 1}
                )
            ).status_code == 200
        assert (await upload(owner, parent)).status_code == 409 and len(files(auth_env)) == 3


async def test_durable_owner_upload_quota_applies_to_retries(auth_env):
    async with auth_env.client(
        evidence_synthetic_intake=True, evidence_upload_account_limit=1
    ) as owner:
        parent = await prepare(auth_env, owner)
        key = uuid.uuid4()
        assert (await upload(owner, parent, request_id=key)).status_code == 200
        assert (await upload(owner, parent, request_id=key)).status_code == 429
        assert len(files(auth_env)) == 1


async def test_runtime_rechecks_mode_and_actual_schema_before_consuming_bytes(
    auth_env, monkeypatch
):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        settings = runtime(owner)[1]
        settings.environment = "development"
        assert (await upload(owner, parent)).status_code == 503
        settings.environment = "test"
        monkeypatch.setattr(evidence, "migration_heads", lambda: {"UNTRUSTED_SCHEMA"})
        assert (await upload(owner, parent)).status_code == 503
        assert not files(auth_env)


async def test_recovery_detects_bad_history_and_missing_or_changed_document_bytes(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        row = (await upload(owner, parent)).json()
        async with auth_env.engine.connect() as db:
            references = await recovery.media_references(db)
            references[f"evidence/{uuid.uuid4().hex}.quarantine"] = next(iter(references.values()))
            with pytest.raises(ValueError, match="Referenced media is missing"):
                await asyncio.to_thread(recovery.inventory_media, runtime(owner)[1], references)
        async with auth_env.engine.begin() as db:
            async with db.begin_nested() as transaction:
                await db.execute(update(EvidenceDocument).values(content_digest="f" * 64))
                references = await recovery.media_references(db)
                with pytest.raises(ValueError, match="does not match"):
                    await asyncio.to_thread(recovery.inventory_media, runtime(owner)[1], references)
                await transaction.rollback()
        async with auth_env.engine.begin() as db:
            await db.execute(update(EvidenceEvent).values(action="withdrawn"))
        async with AsyncSession(auth_env.engine) as db:
            assert await evidence.history_findings(db) == 1
        assert len(files(auth_env)) == 1 and files(auth_env)[0].stem == uuid.UUID(row["id"]).hex
