import asyncio
import os
import uuid
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import SessionTransaction

from app.core.config import BACKEND_DIRECTORY
from app.models.evidence import EvidenceDocument, EvidenceEvent
from app.models.property import Property
from app.services import evidence
from app.services import media_recovery as recovery
from app.services.evidence_render import run_one as render_document
from app.services.evidence_scan import run_one as scan_document
from tests.auth.support import PASSWORD, csrf, migrate, post
from tests.auth.test_evidence_policy import record, recorded_payload
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.auth.test_property import ROOT, create, landlord, write
from tests.auth.test_review import read_review
from tests.evidence_fixtures import pdf
from tests.media_scanner_fixture import synthetic_scanner
from tests.photo_fixtures import picture
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration


async def prepare(auth_env, owner):
    await landlord(auth_env, owner)
    parent = (await create(owner)).json()["id"]
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await record(admin, recorded_payload())).status_code == 200
    return parent


async def upload(client, parent, content=None, request_id=None, purpose="identity", **headers):
    token = await csrf(client)
    return await client.post(
        f"{ROOT}/{parent}/evidence/{purpose}/{request_id or uuid.uuid4()}/upload",
        content=pdf() if content is None else content,
        headers={"Content-Type": "application/octet-stream", "X-CSRF-Token": token, **headers},
    )


async def listing(client, parent):
    return await client.get(f"{ROOT}/{parent}/evidence")


def files(auth_env):
    return list((auth_env.mailbox / "evidence").glob("*.quarantine"))


async def test_default_runtime_denies_before_reading_and_retains_no_files(auth_env):
    async with auth_env.client() as owner:
        parent = await prepare(auth_env, owner)
        consumed = []

        async def stream():
            consumed.append(True)
            yield b"PRIVATE_DOCUMENT"

        token = await csrf(owner)
        response = await owner.post(
            f"{ROOT}/{parent}/evidence/identity/{uuid.uuid4()}/upload",
            content=stream(),
            headers={"Content-Type": "application/octet-stream", "X-CSRF-Token": token},
        )
        assert response.status_code == 503 and not consumed and not files(auth_env)
        data = (await listing(owner, parent)).json()
        assert not data["synthetic_intake_available"] and not data["intake_enabled"]


async def test_pdf_image_quarantine_metadata_and_no_file_or_staff_access(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner, auth_env.client() as staff:
        parent = await prepare(auth_env, owner)
        for content, purpose in ((pdf(), "identity"), (picture(), "letting_authority")):
            result = await upload(
                owner,
                parent,
                content=content,
                purpose=purpose,
                **{"X-Filename": "PRIVATE_PERSON.pdf"},
            )
            assert result.status_code == 200
            row = result.json()
            assert row["binding_current"] and row["scan_state"] == "pending"
            assert not row["preview_available"] and not row["staff_file_access_enabled"]
            assert not (await read_review(owner, parent))["publication_eligible"]
            assert (
                "PRIVATE_PERSON" not in result.text
                and "digest" not in result.text
                and "policy_version" not in result.text
            )
            assert "no-store" in result.headers["cache-control"]
            assert (
                auth_env.mailbox / "evidence" / f"{uuid.UUID(row['id']).hex}.quarantine"
            ).read_bytes() == content
            for suffix in (
                f"/evidence/{row['id']}",
                f"/evidence/{row['id']}/preview",
                f"/evidence/{row['id']}/original",
            ):
                assert (await owner.get(f"{ROOT}/{parent}{suffix}")).status_code == 404
        await administrator(auth_env, staff, email="reader@example.com")
        assert (await listing(staff, parent)).status_code == 403
        data = (await listing(owner, parent)).json()
        assert (
            data["synthetic_intake_available"]
            and not data["intake_enabled"]
            and len(data["items"]) == 2
        )


async def test_other_owner_anonymous_csrf_origin_and_binary_exception_are_isolated(auth_env):
    async with (
        auth_env.client(evidence_synthetic_intake=True) as owner,
        auth_env.client(evidence_synthetic_intake=True) as other,
        auth_env.client() as guest,
    ):
        parent = await prepare(auth_env, owner)
        await landlord(auth_env, other, "other@example.com")
        assert (await listing(guest, parent)).status_code == 401
        assert (await listing(other, parent)).status_code == 404
        assert (await upload(other, parent)).status_code == 404
        url = f"{ROOT}/{parent}/evidence/identity/{uuid.uuid4()}/upload"
        assert (
            await owner.post(
                url, content=pdf(), headers={"Content-Type": "application/octet-stream"}
            )
        ).status_code == 403
        assert (
            await upload(owner, parent, **{"Origin": "https://evil.invalid"})
        ).status_code == 403
        assert (
            await upload(owner, parent, **{"Content-Type": "application/json"})
        ).status_code == 415
        assert (
            await upload(owner, parent, content=b"a" * (10 * 1024 * 1024 + 1))
        ).status_code == 413
        assert (await upload(owner, parent, content=b"not a document")).status_code == 422
        assert not files(auth_env)


async def test_duplicate_retry_never_rebinds_or_revives_removed_document(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        key = uuid.uuid4()
        first = (await upload(owner, parent, request_id=key)).json()
        assert (await upload(owner, parent, request_id=key)).json()["id"] == first["id"]
        assert (
            await upload(owner, parent, request_id=key, purpose="letting_authority")
        ).status_code == 409
        assert (await upload(owner, parent, request_id=key, content=picture())).status_code == 409
        removed = await write(
            owner, f"/{parent}/evidence/{first['id']}/remove", {"expected_version": 1}
        )
        assert removed.status_code == 200 and removed.json()["state"] == "removed"
        assert not removed.json()["binding_current"]
        assert (await upload(owner, parent, request_id=key)).json()["state"] == "removed"
        assert len(files(auth_env)) == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await evidence.history_findings(db) == 0
            assert list(
                (
                    await db.scalars(select(EvidenceEvent.action).order_by(EvidenceEvent.version))
                ).all()
            ) == ["uploaded", "removed"]


async def test_stale_removal_and_retained_bytes_cannot_be_freed_by_removal(auth_env):
    size = len(pdf())
    async with auth_env.client(
        evidence_synthetic_intake=True, evidence_retained_bytes_limit=size
    ) as owner:
        parent = await prepare(auth_env, owner)
        row = (await upload(owner, parent)).json()
        assert (await upload(owner, parent)).status_code == 409
        assert (
            await write(owner, f"/{parent}/evidence/{row['id']}/remove", {"expected_version": 2})
        ).status_code == 409
        assert (
            await write(owner, f"/{parent}/evidence/{row['id']}/remove", {"expected_version": 1})
        ).status_code == 200
        assert (await upload(owner, parent)).status_code == 409 and len(files(auth_env)) == 1


async def test_concurrent_same_key_has_one_retained_file(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        key = uuid.uuid4()
        result = await asyncio.gather(
            upload(owner, parent, request_id=key), upload(owner, parent, request_id=key)
        )
        assert [item.status_code for item in result] == [200, 200]
        assert result[0].json()["id"] == result[1].json()["id"] and len(files(auth_env)) == 1


async def test_policy_replacement_and_content_reversion_cannot_revive_bindings(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        key = uuid.uuid4()
        assert (await upload(owner, parent, request_id=key)).status_code == 200
        async with auth_env.client() as admin:
            await administrator(
                auth_env, admin, email="replacement@example.com", role="privileged_administrator"
            )
            assert (await record(admin, recorded_payload())).status_code == 200
        assert not (await listing(owner, parent)).json()["items"][0]["binding_current"]
        assert (await upload(owner, parent, request_id=key)).status_code == 409
        second = (await upload(owner, parent)).json()
        current = (await owner.get(f"{ROOT}/{parent}")).json()
        assert (
            await write(
                owner,
                f"/{parent}",
                {"label": "Changed label", "expected_version": current["version"]},
            )
        ).status_code == 200
        assert (
            await write(
                owner,
                f"/{parent}",
                {"label": current["label"], "expected_version": current["version"] + 1},
            )
        ).status_code == 200
        assert not next(
            row
            for row in (await listing(owner, parent)).json()["items"]
            if row["id"] == second["id"]
        )["binding_current"]


async def test_context_change_during_validation_refuses_commit_and_retains_no_file(
    auth_env, monkeypatch
):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        original = evidence.inspect_document

        async def changed(content):
            metadata = await original(content)
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(Property)
                    .where(Property.id == uuid.UUID(parent))
                    .values(version=Property.version + 1)
                )
            return metadata

        monkeypatch.setattr(evidence, "inspect_document", changed)
        assert (await upload(owner, parent)).status_code == 409
        assert not files(auth_env) and (await listing(owner, parent)).json()["items"] == []


@pytest.mark.parametrize("phase", ["validation", "storage"])
async def test_policy_expiry_after_awaited_work_refuses_intake_and_preserves_no_new_file(
    auth_env, monkeypatch, phase
):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        async with auth_env.client() as admin:
            await administrator(
                auth_env, admin, email="expiry-reader@example.com", role="privileged_administrator"
            )
            deadline = datetime.fromisoformat(
                (await admin.get("/api/v1/auth/evidence-policy")).json()["decision"]["valid_until"]
            )
        if phase == "validation":
            original = evidence.inspect_document

            async def expire(content):
                value = await original(content)
                monkeypatch.setattr(evidence, "utc_now", lambda: deadline)
                return value

            monkeypatch.setattr(evidence, "inspect_document", expire)
        else:
            original = evidence.store_original

            def expire(*args):
                value = original(*args)
                monkeypatch.setattr(evidence, "utc_now", lambda: deadline)
                return value

            monkeypatch.setattr(evidence, "store_original", expire)
        assert (await upload(owner, parent)).status_code == 409
        assert not files(auth_env) and not (await listing(owner, parent)).json()["items"]


async def test_ambiguous_committed_receipt_keeps_original_and_same_key_retry_is_safe(
    auth_env, monkeypatch
):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        key = uuid.uuid4()
        original = SessionTransaction.commit
        committed = []

        def uncertain(transaction, *args, **kwargs):
            selected = transaction.parent is None and any(
                isinstance(row, EvidenceDocument)
                for row in transaction.session.identity_map.values()
            )
            result = original(transaction, *args, **kwargs)
            if selected:
                committed.append(True)
                raise SQLAlchemyError("Synthetic committed receipt interruption")
            return result

        with monkeypatch.context() as scope:
            scope.setattr(SessionTransaction, "commit", uncertain)
            assert (await upload(owner, parent, request_id=key)).status_code == 503
        assert committed and len(files(auth_env)) == 1
        retry = await upload(owner, parent, request_id=key)
        assert retry.status_code == 200 and len(files(auth_env)) == 1
        assert len((await listing(owner, parent)).json()["items"]) == 1


async def test_archive_and_closure_withdraw_in_the_same_transaction(auth_env):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        row = (await upload(owner, parent)).json()
        assert (
            await write(owner, f"/{parent}/archive", {"expected_version": 1})
        ).status_code == 200
        saved = (await listing(owner, parent)).json()["items"][0]
        assert saved["state"] == "withdrawn" and saved["version"] == 2
        assert len(files(auth_env)) == 1 and saved["id"] == row["id"]
        parent = (await create(owner)).json()["id"]
        assert (await upload(owner, parent)).status_code == 200
        assert (
            await post(owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"})
        ).status_code == 202
        assert (await listing(owner, parent)).status_code == 401
        async with AsyncSession(auth_env.engine) as db:
            assert set((await db.scalars(select(EvidenceDocument.state))).all()) == {"withdrawn"}
            assert await evidence.history_findings(db) == 0


async def test_storage_failure_rolls_back_and_database_rejects_invalid_formats(
    auth_env, monkeypatch
):
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        original = evidence.store_original

        def unavailable(*args):
            raise OSError("PRIVATE_STORAGE_DIAGNOSTIC")

        monkeypatch.setattr(evidence, "store_original", unavailable)
        response = await upload(owner, parent)
        assert response.status_code == 503 and "PRIVATE_STORAGE_DIAGNOSTIC" not in response.text
        assert not files(auth_env) and (await listing(owner, parent)).json()["items"] == []
        monkeypatch.setattr(evidence, "store_original", original)
        assert (await upload(owner, parent)).status_code == 200
        async with auth_env.engine.begin() as db:
            for patch in (
                {"pages": None},
                {"document_format": "SVG"},
                {"width": 10},
                {"byte_size": 10485761},
                {"state": "removed"},
            ):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(update(EvidenceDocument).values(**patch))


async def test_migration_drift_and_nonempty_downgrade_refusal(auth_env):
    await migrate(auth_env.database_url, "downgrade", "0020_evidence_policy")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.client(evidence_synthetic_intake=True) as owner:
        parent = await prepare(auth_env, owner)
        assert (await upload(owner, parent)).status_code == 200
        with pytest.raises(RuntimeError, match="Refusing to discard retained document history"):
            await migrate(auth_env.database_url, "downgrade", "0020_evidence_policy")
        assert len((await listing(owner, parent)).json()["items"]) == 1


async def test_nonempty_database_and_evidence_restore_preserves_removed_and_orphan_files(
    auth_env, monkeypatch
):
    script = recovery_script()
    destination = auth_env.mailbox / "evidence-snapshot"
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
    with synthetic_scanner() as (port, captured):
        async with auth_env.client(
            evidence_synthetic_intake=True, media_scanner="clamav", media_clamav_port=port
        ) as owner:
            parent = await prepare(auth_env, owner)
            row = (await upload(owner, parent)).json()
            assert await scan_document(
                *runtime(owner)
            )  # synthetic protocol only; no real scanner activation
            assert await render_document(*runtime(owner))
            assert (
                await write(
                    owner, f"/{parent}/evidence/{row['id']}/remove", {"expected_version": 1}
                )
            ).status_code == 200
            assert (await upload(owner, parent, content=picture())).status_code == 200
            assert await scan_document(*runtime(owner))
            assert await render_document(*runtime(owner))
            orphan = auth_env.mailbox / "evidence" / f"{uuid.uuid4().hex}.quarantine"
            orphan.write_bytes(b"synthetic interrupted uncommitted original")
            derivative_orphan = (
                auth_env.mailbox / "evidence-derivatives" / f"{uuid.uuid4().hex}.webp"
            )
            derivative_orphan.write_bytes(b"synthetic inaccessible partial page orphan")
            before = await script.fingerprint(auth_env.engine)
            result = await script.backup_restore(
                runtime(owner)[1],
                auth_env.engine,
                destination,
                environment,
                Path(r"C:\Program Files\PostgreSQL\18\bin"),
            )
            recovery.seal_snapshot(destination)
            recovery.verify_snapshot(destination)
            assert result["restored_tables"] == 100 and result["restored_media_files"] == 6
            assert result["preserved_orphan_files"] == 2 and result["row_fingerprints_match"]
            assert result["restored_media_references_match"]
            assert await script.fingerprint(auth_env.engine) == before
            drill = BACKEND_DIRECTORY.parent / ".local/recovery-drills" / result["media_drill_id"]
            assert (drill / "evidence" / orphan.name).read_bytes() == orphan.read_bytes()
            for path in (auth_env.mailbox / "evidence-derivatives").glob("*.webp"):
                assert (
                    drill / "evidence_derivatives" / path.name
                ).read_bytes() == path.read_bytes()
            assert (await listing(owner, parent)).json()["items"][0]["state"] == "removed"
        assert captured == [pdf(), picture()]
