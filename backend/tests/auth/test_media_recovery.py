import os
import shutil
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from app.core.config import BACKEND_DIRECTORY
from app.services import media_recovery as recovery
from app.services.media import run_one
from tests.auth.support import post
from tests.auth.test_assignment import assign as assign_verifier
from tests.auth.test_assignment import respond as verifier_respond
from tests.auth.test_availability import declare
from tests.auth.test_evidence_policy import record as record_evidence_policy
from tests.auth.test_evidence_policy import recorded_payload
from tests.auth.test_geography import add, choose, tree
from tests.auth.test_lifecycle import administrator
from tests.auth.test_listing_details import save_details
from tests.auth.test_media import runtime
from tests.auth.test_photo import prepare, upload
from tests.auth.test_pilot import approved_payload, record
from tests.auth.test_property import ROOT, write
from tests.auth.test_rental import save
from tests.auth.test_review import FIELDS, act
from tests.media_scanner_fixture import synthetic_scanner
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration


async def test_real_database_dump_and_media_drill_preserve_removed_state_and_orphans(
    auth_env, monkeypatch
):
    script = recovery_script()
    destination = auth_env.mailbox / "recovery-snapshot"
    destination.mkdir()
    drill = recovery.fresh_drill_path()
    monkeypatch.setattr(script, "fresh_drill_path", lambda: drill)

    def synthetic_source(directory):
        for name in ("source.zip", "source-sha256.json", "configuration.env"):
            (directory / name).write_bytes(b"synthetic source/config fixture")
        return 1

    monkeypatch.setattr(script, "source_snapshot", synthetic_source)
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
    before = None
    try:
        with synthetic_scanner() as (port, _):
            async with auth_env.client(media_scanner="clamav", media_clamav_port=port) as client:
                _, parent = await prepare(auth_env, client)
                assert (
                    await write(client, f"/{parent}", {**FIELDS, "expected_version": 1})
                ).status_code == 200
                assert (await save(client, parent, available_from="2026-10-01")).status_code == 200
                assert (await save_details(client, parent, share_phone=True)).status_code == 200
                async with auth_env.client() as catalog_admin:
                    await administrator(
                        auth_env, catalog_admin, "geo@example.com", "privileged_administrator"
                    )
                    _, selected_region, selected_area, _ = await tree(catalog_admin)
                    second_area = (
                        await add(
                            catalog_admin,
                            "neighborhood",
                            selected_region,
                            "Synthetic Recovery Second Area",
                        )
                    ).json()["id"]
                    assert (await record(catalog_admin)).status_code == 200
                    assert (
                        await record(
                            catalog_admin,
                            approved_payload(selected_region, [selected_area, second_area]),
                        )
                    ).status_code == 200
                    assert (await choose(client, parent, selected_area)).status_code == 200
                    assert (await record_evidence_policy(catalog_admin)).status_code == 200
                    assert (
                        await record_evidence_policy(catalog_admin, recorded_payload())
                    ).status_code == 200
                    assert (
                        await record_evidence_policy(
                            catalog_admin,
                            {"state": "withdrawn", "withdrawal_reason": "access_concern"},
                        )
                    ).status_code == 200
                assert (
                    await declare(client, parent, expected_property_version=4)
                ).status_code == 200
                assert (await act(client, parent)).status_code == 200
                async with auth_env.client() as admin:
                    await administrator(auth_env, admin)
                    async with auth_env.client() as verifier:
                        await administrator(
                            auth_env, verifier, "restore-verifier@example.com", "property_verifier"
                        )
                        verifier_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
                        assert (
                            await assign_verifier(admin, parent, verifier_id)
                        ).status_code == 200
                        assert (await verifier_respond(verifier, parent)).status_code == 200
                    current = (
                        await admin.get(f"/api/v1/auth/admin/listing-reviews/{parent}")
                    ).json()
                    assert (
                        await post(
                            admin,
                            f"admin/listing-reviews/{parent}/request-changes",
                            {
                                "expected_version": current["review_version"],
                                "expected_context": current["context_digest"],
                                "reasons": ["amenities"],
                            },
                        )
                    ).status_code == 200
                # Correction is historical after explicit resubmission. Rejection
                # must cancel the retained accepted assignment, all in the dump.
                assert (await act(client, parent)).status_code == 200
                async with auth_env.client() as rejection_admin:
                    await administrator(auth_env, rejection_admin, "reject-restore@example.com")
                    current = (
                        await rejection_admin.get(f"/api/v1/auth/admin/listing-reviews/{parent}")
                    ).json()
                    assert (
                        await post(
                            rejection_admin,
                            f"admin/listing-reviews/{parent}/reject",
                            {
                                "expected_version": current["review_version"],
                                "expected_context": current["context_digest"],
                                "reason": "capacity",
                            },
                        )
                    ).status_code == 200
                photo = (await upload(client, parent)).json()
                assert await run_one(*runtime(client))
                assert (
                    await write(
                        client, f"/{parent}/photos/{photo['id']}/remove", {"expected_version": 1}
                    )
                ).status_code == 200
                orphan = auth_env.mailbox / "photos" / ("f" * 32 + ".quarantine")
                orphan.write_bytes(b"synthetic uncertain commit orphan")
                settings = runtime(client)[1]
                before = await script.fingerprint(auth_env.engine)
                # The fixture has guarded/migrated only the isolated auth DB.
                # The public development CLI never accepts this test DB setting.
                result = await script.backup_restore(
                    settings,
                    auth_env.engine,
                    destination,
                    environment,
                    Path(r"C:\Program Files\PostgreSQL\18\bin"),
                )
                recovery.seal_snapshot(destination)
                recovery.verify_snapshot(destination)
                assert result["row_fingerprints_match"]
                assert result["restored_media_references_match"]
                assert result["restored_media_files"] == 3
                assert result["preserved_orphan_files"] == 1
                assert result["restored_tables"] == 100
                assert await script.fingerprint(auth_env.engine) == before
                # Authenticated reads update session last_seen_at; verify the
                # untouched snapshot first, then check effective review status.
                review = (await client.get(f"{ROOT}/{parent}/review")).json()
                assert review["reason"] == "rejected"
                assert review["rejection"]["source_version"] == 2
                assert review["rejection"]["decision_version"] == 3
                assert review["rejection"]["is_current_request"]
                assert review["effective_state"] == "rejected"
                assert not review["publication_eligible"]
                assert review["change_request"]["review_version"] == 1
                assert review["change_request"]["reasons"][0]["code"] == "amenities"
                details = (await client.get(f"{ROOT}/{parent}/details")).json()
                assert details["share_phone"] is True and details["complete"]
                location = (await client.get(f"{ROOT}/{parent}/location")).json()
                assert location["node_id"] == selected_area and not location["pilot_approved"]
                assert len(location["path"]) == 4
                async with auth_env.engine.connect() as connection:
                    assert (
                        await connection.scalar(text("SELECT state FROM verification_assignments"))
                        == "cancelled"
                    )
                    assert (
                        await connection.scalar(
                            text("SELECT count(*) FROM verification_assignment_events")
                        )
                        == 3
                    )
                    assert (
                        await connection.scalar(text("SELECT due_at FROM verification_assignments"))
                        is not None
                    )
                assert (drill / "originals" / orphan.name).read_bytes() == orphan.read_bytes()
                assert (
                    await client.get(f"{ROOT}/{parent}/photos/{photo['id']}/preview")
                ).status_code == 404
                async with auth_env.engine.connect() as connection:
                    assert (
                        await connection.scalar(
                            text(
                                "SELECT count(*) FROM pg_database "
                                "WHERE datname LIKE 'dwellground_recovery_%'"
                            )
                        )
                        == 0
                    )
    finally:
        if drill.exists():
            expected_parent = (BACKEND_DIRECTORY.parent / ".local/recovery-drills").resolve()
            assert drill.resolve().parent == expected_parent
            shutil.rmtree(drill)


async def test_snapshot_lock_blocks_writes_but_releases_after_interruption(auth_env):
    script = recovery_script()
    async with script.locked_source(auth_env.engine) as (source, snapshot):
        assert snapshot
        async with auth_env.engine.begin() as writer:
            await writer.execute(text("SET LOCAL lock_timeout='100ms'"))
            with pytest.raises(DBAPIError):
                async with writer.begin_nested():
                    await writer.execute(text("UPDATE users SET full_name=full_name"))
        assert await source.scalar(text("SELECT count(*) FROM users")) == 0
    async with auth_env.engine.begin() as writer:
        await writer.execute(text("SET LOCAL lock_timeout='100ms'"))
        await writer.execute(text("UPDATE users SET full_name=full_name"))
    with pytest.raises(RuntimeError):
        async with script.locked_source(auth_env.engine):
            raise RuntimeError("synthetic interrupted snapshot")
    async with auth_env.engine.begin() as writer:
        await writer.execute(text("SET LOCAL lock_timeout='100ms'"))
        await writer.execute(text("UPDATE users SET full_name=full_name"))


@pytest.mark.parametrize("phase", ["dump", "restore", "media"])
async def test_failed_drill_leaves_no_completion_marker_or_restore_database(
    phase, auth_env, monkeypatch
):
    script = recovery_script()
    destination = auth_env.mailbox / "failed-snapshot"
    destination.mkdir()

    original_run_pg = script.run_pg

    def interrupted(binary, arguments, environment):
        if binary.stem == ("pg_dump" if phase == "dump" else "pg_restore") and phase != "media":
            raise RuntimeError("synthetic recovery interruption")
        return original_run_pg(binary, arguments, environment)

    def failed_media(*args):
        raise RuntimeError("synthetic recovery interruption")

    monkeypatch.setattr(script, "run_pg", interrupted)
    monkeypatch.setattr(script, "source_snapshot", lambda _: 0)
    if phase == "media":
        monkeypatch.setattr(script, "restore_media", failed_media)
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
    async with auth_env.client() as client:
        with pytest.raises(RuntimeError, match="synthetic recovery interruption"):
            await script.backup_restore(
                runtime(client)[1],
                auth_env.engine,
                destination,
                environment,
                Path(r"C:\Program Files\PostgreSQL\18\bin"),
            )
    assert not (destination / "snapshot.json").exists()
    async with auth_env.engine.connect() as connection:
        assert (
            await connection.scalar(
                text("SELECT count(*) FROM pg_database WHERE datname LIKE 'dwellground_recovery_%'")
            )
            == 0
        )
