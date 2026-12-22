import asyncio
import os
import threading
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, AsyncSessionTransaction

from app.core.auth_security import new_session_secret, secret_hash
from app.models.auth import AuthSession, UserRole
from app.models.review import ReviewEvent
from app.models.visit_photo_access import VisitPhotoAccessEvent, VisitPhotoAccessGrant
from app.models.visit_photo_render import VisitPhotoDerivative
from app.services import evidence_storage, media_recovery
from app.services import visit_photo_access as access
from tests.auth.support import post
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_property import write
from tests.auth.test_visit_photo import consent
from tests.auth.test_visit_photo_access import (
    OPTIONS,
    issue,
    listing,
    read,
    ready,
    revoke,
    state,
)
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration


async def test_second_valid_session_cannot_replay_visit_grant(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
        auth_env.client(**OPTIONS) as other,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        actor_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
        secret = new_session_secret()
        async with AsyncSession(auth_env.engine) as db, db.begin():
            previous = (
                await db.scalars(
                    select(AuthSession).where(
                        AuthSession.user_id == uuid.UUID(actor_id), AuthSession.revoked_at.is_(None)
                    )
                )
            ).one()
            db.add(
                AuthSession(
                    id=uuid.uuid4(),
                    user_id=previous.user_id,
                    token_hash=secret_hash(secret),
                    created_at=previous.created_at,
                    last_seen_at=previous.last_seen_at,
                    expires_at=previous.expires_at,
                    idle_timeout_seconds=previous.idle_timeout_seconds,
                    remembered=previous.remembered,
                    role_fingerprint=previous.role_fingerprint,
                    mfa_authenticated_at=previous.mfa_authenticated_at,
                )
            )
        other.cookies.set("dwellground_session", secret)
        assert (await other.get("/api/v1/auth/me")).status_code == 200
        assert (await read(other, grant)).status_code == 404
        assert (await revoke(other, grant)).status_code == 404
        assert (await read(verifier, grant)).status_code == 200


@pytest.mark.parametrize(
    "change", ["session", "mfa", "role", "property", "policy", "disabled", "scanner"]
)
async def test_changed_authorization_or_context_never_returns_photo(auth_env, monkeypatch, change):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        actor_id = uuid.UUID((await verifier.get("/api/v1/auth/me")).json()["id"])
        if change in {"session", "mfa", "role"}:
            async with auth_env.engine.begin() as db:
                if change == "role":
                    await db.execute(
                        UserRole.__table__.insert().values(user_id=actor_id, role="tenant")
                    )
                else:
                    values = (
                        {"revoked_at": access.now()}
                        if change == "session"
                        else {"mfa_authenticated_at": None}
                    )
                    await db.execute(
                        update(AuthSession).where(AuthSession.user_id == actor_id).values(**values)
                    )
        elif change == "property":
            assert (
                await write(owner, f"/{parent}", {"expected_version": 1, "label": "Changed source"})
            ).status_code == 200
        elif change == "policy":
            async with auth_env.client() as policy:
                await administrator(
                    auth_env,
                    policy,
                    "new-visit-access-policy@example.com",
                    "privileged_administrator",
                )
                assert (await record(policy, recorded_payload())).status_code == 200
        elif change == "disabled":
            runtime(verifier)[1].visit_photo_synthetic_access = False
        else:
            runtime(verifier)[1].media_scanner = "unconfigured"
        response = await read(verifier, grant)
        assert response.status_code in {401, 403, 404, 409, 503}
        assert not response.content.startswith(b"RIFF")
        if change not in {"session", "mfa", "role"}:
            assert (await revoke(verifier, grant)).status_code == 200
        async with AsyncSession(auth_env.engine) as db:
            assert await access.history_findings(db) == 0


async def test_original_random_ids_and_stale_context_cannot_issue_grants(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, photo = await ready(auth_env, owner, admin, verifier, monkeypatch)
        current = (await listing(verifier, parent)).json()
        for resource in (photo["id"], str(uuid.uuid4())):
            assert (
                await post(
                    verifier,
                    f"visit-photo-access/{parent}/grants",
                    {"resource_id": resource, "expected_context": current["context_digest"]},
                )
            ).status_code == 404
        assert (
            await post(
                verifier,
                f"visit-photo-access/{parent}/grants",
                {"resource_id": current["items"][0]["id"], "expected_context": "f" * 64},
            )
        ).status_code == 409
        assert not (await state(auth_env))[0]


@pytest.mark.parametrize("change", ["bytes", "page", "grant", "source"])
async def test_changed_bytes_and_retained_bindings_fail_closed(auth_env, monkeypatch, change):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        if change == "bytes":
            for path in (auth_env.mailbox / "evidence-derivatives").glob("*.webp"):
                path.write_bytes(b"synthetic damaged derivative")
        else:
            async with auth_env.engine.begin() as db:
                if change == "page":
                    await db.execute(update(VisitPhotoDerivative).values(content_digest="f" * 64))
                elif change == "grant":
                    await db.execute(update(VisitPhotoAccessGrant).values(binding_digest="f" * 64))
                else:
                    await db.execute(update(ReviewEvent).values(context_digest="f" * 64))
        response = await read(verifier, grant)
        assert response.status_code == 503 and not response.content.startswith(b"RIFF")
        assert "read" not in [e.action for e in (await state(auth_env))[1]]
        async with AsyncSession(auth_env.engine) as db:
            assert await access.history_findings(db) == (0 if change == "bytes" else 1)


@pytest.mark.parametrize("stage", ["before_read", "after_read", "after_flush", "after_commit"])
async def test_expiry_crossings_never_return_bytes(auth_env, monkeypatch, stage):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        expires = (await state(auth_env))[0][0].expires_at
        if stage == "before_read":
            monkeypatch.setattr(access, "now", lambda: expires)
        elif stage == "after_read":
            original = access.base.read_image

            def late(item):
                result = original(item)
                monkeypatch.setattr(access, "now", lambda: expires)
                return result

            monkeypatch.setattr(access.base, "read_image", late)
        elif stage == "after_flush":
            original = access.record

            async def late(db, record, action, events=None):
                result = await original(db, record, action, events)
                if action == "read":
                    monkeypatch.setattr(access, "now", lambda: expires)
                return result

            monkeypatch.setattr(access, "record", late)
        else:
            original_read, original_exit = access.read, AsyncSessionTransaction.__aexit__

            async def mark(db, *args):
                result = await original_read(db, *args)
                db.info["visit_read_until"] = result[1]
                return result

            async def late(transaction, *args):
                result = await original_exit(transaction, *args)
                if not transaction.nested and transaction.session.info.get("visit_read_until"):
                    monkeypatch.setattr(access, "now", lambda: expires)
                return result

            monkeypatch.setattr(access, "read", mark)
            monkeypatch.setattr(AsyncSessionTransaction, "__aexit__", late)
        assert (await read(verifier, grant)).status_code == 409
        events = [e.action for e in (await state(auth_env))[1]]
        assert events == (["issued", "read"] if stage == "after_commit" else ["issued", "denied"])
        assert (await revoke(verifier, grant)).status_code == 200


async def test_withdrawal_waits_for_authorized_read_then_revokes(auth_env, monkeypatch):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        entered, release, loop = asyncio.Event(), threading.Event(), asyncio.get_running_loop()
        original = access.base.read_image

        def paused(item):
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(10):
                raise RuntimeError("Synthetic visit viewer barrier timed out")
            return original(item)

        monkeypatch.setattr(access.base, "read_image", paused)
        reading, withdrawing = asyncio.create_task(read(verifier, grant)), None
        try:
            await asyncio.wait_for(entered.wait(), 10)
            withdrawing = asyncio.create_task(consent(owner, parent, "withdrawn"))
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(withdrawing), 0.2)
        finally:
            release.set()
            assert (await asyncio.wait_for(reading, 15)).status_code == 200
            if withdrawing:
                assert (await asyncio.wait_for(withdrawing, 15)).status_code == 200
        assert (await read(verifier, grant)).status_code == 409
        assert [e.action for e in (await state(auth_env))[1]] == ["issued", "read", "revoked"]


@pytest.mark.parametrize(
    "stage", ["read_audit", "cancellation", "commit_rollback", "commit_uncertain"]
)
async def test_database_failures_return_no_bytes_and_keep_history(auth_env, monkeypatch, stage):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        original_record, original_exit = access.record, AsyncSessionTransaction.__aexit__

        async def fail_record(db, record, action, events=None):
            if action == ("revoked" if stage == "cancellation" else "read"):
                if stage in {"read_audit", "cancellation"}:
                    raise SQLAlchemyError("Synthetic visit audit failure")
            result = await original_record(db, record, action, events)
            if action == "read":
                db.info["visit_read_written"] = True
            return result

        async def fail_exit(transaction, *args):
            if not transaction.nested and transaction.session.info.get("visit_read_written"):
                if stage == "commit_uncertain":
                    await original_exit(transaction, *args)
                else:
                    await transaction.rollback()
                raise SQLAlchemyError("Synthetic interrupted visit read commit")
            return await original_exit(transaction, *args)

        with monkeypatch.context() as scoped:
            scoped.setattr(access, "record", fail_record)
            if stage.startswith("commit_"):
                scoped.setattr(AsyncSessionTransaction, "__aexit__", fail_exit)
            result = (
                await consent(owner, parent, "withdrawn")
                if stage == "cancellation"
                else await read(verifier, grant)
            )
            assert result.status_code == 503 and not result.content.startswith(b"RIFF")
        grants, events = await state(auth_env)
        assert grants[0].revoked_at is None
        assert [e.action for e in events] == (
            ["issued", "read"] if stage == "commit_uncertain" else ["issued"]
        )
        assert (await read(verifier, grant)).status_code == 200
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        async with AsyncSession(auth_env.engine) as db:
            assert await access.history_findings(db) == 0


async def test_retained_grant_cap_counts_revoked_grants_and_serializes_issuance(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        monkeypatch.setattr(access, "MAX_GRANTS", 1)
        results = await asyncio.wait_for(
            asyncio.gather(issue(verifier, parent), issue(admin, parent)), 30
        )
        assert sorted(r.status_code for r in results) == [200, 409]
        client = verifier if results[0].status_code == 200 else admin
        grant = next(r.json()["id"] for r in results if r.status_code == 200)
        assert (await revoke(client, grant)).status_code == 200
        assert (await issue(verifier, parent)).status_code == 409
        assert len((await state(auth_env))[0]) == 1
        assert (await consent(owner, parent, "withdrawn")).status_code == 200


async def test_terminal_audit_capacity_is_reserved_for_quota_independent_withdrawal(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant_id = uuid.UUID((await issue(verifier, parent)).json()["id"])
        async with AsyncSession(auth_env.engine) as db, db.begin():
            grant = await db.get(VisitPhotoAccessGrant, grant_id)
            previous = (await access.history(db, grant))[-1].digest
            timestamp = access.now()
            for sequence in range(2, 1000):
                previous = access.base.digest([previous, sequence, "denied", timestamp])
                db.add(
                    VisitPhotoAccessEvent(
                        grant_id=grant_id,
                        sequence=sequence,
                        action="denied",
                        created_at=timestamp,
                        digest=previous,
                    )
                )
        assert (await read(verifier, grant_id)).status_code == 409
        runtime(owner)[1].visit_photo_synthetic_access = False
        runtime(owner)[1].visit_photos_synthetic = False
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        _, events = await state(auth_env)
        assert len(events) == 1000 and events[-1].action == "revoked"
        async with AsyncSession(auth_env.engine) as db:
            assert await access.history_findings(db) == 0


async def test_nonempty_visit_grants_audits_and_retained_media_restore(auth_env, monkeypatch):
    script = recovery_script()
    destination = auth_env.mailbox / "visit-access-snapshot"
    destination.mkdir()

    def source(directory):
        for name in ("source.zip", "source-sha256.json", "configuration.env"):
            (directory / name).write_bytes(b"Synthetic source/config")
        return 1

    monkeypatch.setattr(script, "source_snapshot", source)
    url = make_url(auth_env.database_url.get_secret_value())
    environment = {
        **os.environ,
        "PGHOST": "127.0.0.1",
        "PGPORT": "15432",
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": "dwellground_auth_test",
        "PGCONNECT_TIMEOUT": "5",
    }
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent, _ = await ready(auth_env, owner, admin, verifier, monkeypatch)
        grant = (await issue(verifier, parent)).json()["id"]
        assert (await read(verifier, grant)).status_code == 200
        assert (await consent(owner, parent, "withdrawn")).status_code == 200
        settings = runtime(verifier)[1]
        (evidence_storage.derivative_directory(settings) / f"{uuid.uuid4().hex}.webp").write_bytes(
            b"Retained uncertain derivative"
        )
        before = await script.fingerprint(auth_env.engine)
        result = await script.backup_restore(
            settings,
            auth_env.engine,
            destination,
            environment,
            Path(r"C:\Program Files\PostgreSQL\18\bin"),
        )
        media_recovery.seal_snapshot(destination)
        media_recovery.verify_snapshot(destination)
        assert result["restored_tables"] == 101 and result["restored_media_files"] == 3
        assert result["preserved_orphan_files"] == 1 and result["row_fingerprints_match"]
        assert result["restored_media_references_match"]
        assert await script.fingerprint(auth_env.engine) == before
        async with AsyncSession(auth_env.engine) as db:
            assert await access.history_findings(db) == 0
        assert [e.action for e in (await state(auth_env))[1]] == ["issued", "read", "revoked"]
