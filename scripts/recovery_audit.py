"""Audit/snapshot/restore only DWELLGROUND's guarded local development database, or
with --live-test the separate live-test database (decision 169).

Stop the project's API/worker before --backup-restore for a quiescent snapshot.
Development snapshots go to .local/recovery, live-test ones to .local/live-test/recovery;
both use the same sealed format, so --verify-snapshot and --restore-snapshot accept
either.
--restore-snapshot DIRECTORY restores an existing sealed snapshot (for example one
decrypted by offsite_backup.py restore) into a fresh recovery database and drill
folder, checks it and times each phase; --keep leaves that database for switch-over.
Never prints row contents, database URLs or passwords.
"""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from app.core.database import migration_heads
from app.models import Base
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.models.retention import MediaErasure
from app.services.area_observation import history_findings as area_findings
from app.services.evidence import history_findings as evidence_history_findings
from app.services.evidence_policy import (
    history_findings as evidence_policy_history_findings,
)
from app.services.evidence_render import history_findings as evidence_render_findings
from app.services.evidence_scan import history_findings as evidence_scan_findings
from app.services.local_staff import (
    assert_owned_live_test_database,
    assert_owned_staff_database,
)
from app.services.media import MAX_DERIVATIVE_BYTES, derivative_directory
from app.services.media_recovery import (
    archive_media,
    file_record,
    fresh_drill_path,
    inventory_media,
    media_references,
    restore_media,
    seal_snapshot,
    verify_restored_references,
    verify_snapshot,
)
from app.services.photo import quarantine_directory
from app.services.pilot import history_findings as pilot_history_findings
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def pg_program(binaries, name):
    """A PostgreSQL program: name.exe on Windows, plain name on the Linux server."""
    return binaries / (f"{name}.exe" if os.name == "nt" else name)


SNAPSHOTS = WORKSPACE / ".local/recovery"
LIVE_SNAPSHOTS = WORKSPACE / ".local/live-test/recovery"
LIVE_ENV = WORKSPACE / ".local/live-test/live-test.env"


INVARIANT_NAMES = (
    "unvalidated_constraints",
    "invalid_indexes",
    "closed_owner_drafts",
    "unarchived_offers",
    "unwithdrawn_availability",
    "availability_future_versions",
    "unarchived_review_requests",
    "review_offer_mismatch",
    "triage_event_mismatch",
    "rejection_event_mismatch",
    "rejected_request_without_decision",
    "rejection_event_without_reason",
    "details_event_mismatch",
    "location_event_mismatch",
    "pilot_history_mismatch",
    "evidence_policy_history_mismatch",
    "evidence_history_mismatch",
    "evidence_scan_history_mismatch",
    "evidence_render_history_mismatch",
    "evidence_access_history_mismatch",
    "field_visit_history_mismatch",
    "verification_finding_history_mismatch",
    "verification_compensation_history_mismatch",
    "listing_publication_history_mismatch",
    "visit_photo_history_mismatch",
    "visit_photo_scan_history_mismatch",
    "visit_photo_render_history_mismatch",
    "visit_photo_access_history_mismatch",
    "area_observation_history_mismatch",
    "assignment_source_mismatch",
    "assignment_event_mismatch",
    "unwithdrawn_assignments",
    "unwithdrawn_photos",
    "disabled_account_sessions",
    "non_argon2_passwords",
    "missing_originals",
    "changed_originals",
    "orphan_originals",
    "missing_derivatives",
    "changed_derivatives",
    "orphan_derivatives",
)


def require_clean_audit(result):
    if any(result[name] for name in INVARIANT_NAMES):
        raise RuntimeError(
            "Audit findings require investigation; records were preserved."
        )


def complete_clean_snapshot(directory, result):
    # A completion catalog cannot precede the business/security invariant gate.
    require_clean_audit(result)
    seal_snapshot(directory)
    verify_snapshot(directory)


def configuration_args(settings):
    """The settings file a snapshot keeps: the live-test file for live-test snapshots."""
    return (LIVE_ENV,) if settings.environment == "live_test" else ()


def live_target():
    """Live-test settings (its media folders) seen through the schema owner's address,
    which only recovery and the account tools use; servers never get it."""
    if not LIVE_ENV.exists():
        raise RuntimeError("Run live_test.py setup first.")
    owner = None
    for line in LIVE_ENV.read_text(encoding="utf-8-sig").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "DWELLGROUND_MIGRATION_DATABASE_URL" and value.strip():
            owner = value.strip()
    if owner is None:
        raise RuntimeError("Run live_test.py setup first.")
    live = Settings(_env_file=LIVE_ENV)
    return live.model_copy(update={"database_url": SecretStr(owner)})


def source_snapshot(destination, configuration=None):
    excluded = {"node_modules", ".next", "__pycache__", ".pytest_cache", ".ruff_cache"}
    candidates = [WORKSPACE / name for name in ("README.md", "AGENTS.md", ".gitignore")]
    for directory in ("backend", "frontend", "scripts", "docs"):
        for parent, directories, filenames in os.walk(WORKSPACE / directory):
            directories[:] = [
                name
                for name in directories
                if name not in excluded and not name.endswith(".egg-info")
            ]
            candidates.extend(Path(parent) / name for name in filenames)
    manifest = {}
    with zipfile.ZipFile(
        destination / "source.zip", "x", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for path in sorted(candidates):
            relative = path.relative_to(WORKSPACE)
            if (
                not path.is_file()
                or path.is_symlink()
                or set(relative.parts) & excluded
                or path.name.startswith(".env")
                and path.name != ".env.example"
                or path.suffix in {".pyc", ".tsbuildinfo", ".log"}
            ):
                continue
            data = path.read_bytes()
            manifest[relative.as_posix()] = hashlib.sha256(data).hexdigest()
            archive.writestr(relative.as_posix(), data)
    (destination / "source-sha256.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    shutil.copyfile(
        configuration or WORKSPACE / "backend/.env", destination / "configuration.env"
    )
    (destination / "configuration.env").chmod(0o600)
    return len(manifest)


async def fingerprint(engine):
    async with engine.connect() as connection:
        return await connection_fingerprint(connection)


async def connection_fingerprint(connection):
    result = {}
    names = (
        (
            await connection.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
                )
            )
        )
        .scalars()
        .all()
    )
    if not set(names) <= {"alembic_version", *Base.metadata.tables}:
        raise RuntimeError("Unexpected tables: audit stopped.")
    for name in names:
        # Table identifiers originate in the known metadata allowlist only.
        statement = text(
            f'SELECT row_to_json(t)::text FROM public."{name}" t '
            "ORDER BY row_to_json(t)::text"
        )
        digest = hashlib.sha256()
        count = 0
        for row in (await connection.execute(statement)).scalars():
            digest.update(row.encode("utf-8") + b"\n")
            count += 1
        result[name] = {"rows": count, "sha256": digest.hexdigest()}
    return result


@asynccontextmanager
async def locked_source(engine):
    """Freeze known table writes and export exactly the view used by pg_dump."""
    async with engine.connect() as connection:
        connection = await connection.execution_options(
            isolation_level="REPEATABLE READ"
        )
        async with connection.begin():
            await connection.execute(text("SET LOCAL lock_timeout='5s'"))
            tables = sorted({"alembic_version", *Base.metadata.tables})
            identifiers = ", ".join(f'public."{name}"' for name in tables)
            await connection.execute(text(f"LOCK TABLE {identifiers} IN SHARE MODE"))
            snapshot = await connection.scalar(text("SELECT pg_export_snapshot()"))
            yield connection, snapshot


# A pilot-sized dump or restore takes minutes, not seconds. Two hours keeps one stuck
# step inside the 8-hour recovery target while still stopping a hung process.
PG_TIMEOUT_SECONDS = 2 * 60 * 60


def run_pg(binary, arguments, environment):
    completed = subprocess.run(
        [str(binary), *arguments],
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=PG_TIMEOUT_SECONDS,
        creationflags=NO_WINDOW,
        check=False,
    )
    if completed.returncode:
        # SQL errors can contain row contents. Save no raw output in this report.
        raise RuntimeError(f"{binary.stem} did not complete successfully.")
    return completed.stdout


async def rejection_findings(connection):
    """Validate retained decisions, including earlier requests after resubmission."""
    statements = {
        "rejection_event_mismatch": "SELECT count(*) FROM review_rejections r "
        "JOIN review_events s ON s.property_id=r.property_id AND s.version=r.source_version "
        "JOIN review_events d ON d.property_id=r.property_id AND d.version=r.decision_version "
        "WHERE s.action<>'submitted' OR d.action<>'rejected' "
        "OR s.context_digest<>r.context_digest OR d.context_digest<>r.context_digest "
        "OR d.actor_user_id<>r.actor_user_id OR EXISTS "
        "(SELECT 1 FROM review_change_requests c "
        "WHERE c.property_id=r.property_id AND c.review_version=r.source_version)",
        "rejected_request_without_decision": "SELECT count(*) FROM listing_reviews v "
        "LEFT JOIN review_rejections r ON r.property_id=v.property_id "
        "AND r.decision_version=v.version WHERE v.state='rejected' "
        "AND (r.id IS NULL OR r.context_digest<>v.context_digest)",
        "rejection_event_without_reason": "SELECT count(*) FROM review_events e "
        "LEFT JOIN review_rejections r ON r.property_id=e.property_id "
        "AND r.decision_version=e.version WHERE e.action='rejected' AND r.id IS NULL",
    }
    return {
        name: await connection.scalar(text(statement))
        for name, statement in statements.items()
    }


async def audit(settings, engine):
    if settings.environment == "live_test":
        await assert_owned_live_test_database(settings.database_url, engine)
    else:
        await assert_owned_staff_database(settings, engine)
    async with AsyncSession(engine) as database, database.begin():
        result = {"pilot_history_mismatch": await pilot_history_findings(database)}
        result[
            "evidence_policy_history_mismatch"
        ] = await evidence_policy_history_findings(database)
        result["evidence_history_mismatch"] = await evidence_history_findings(database)
        from app.services.evidence_access import history_findings as access_findings

        result["evidence_access_history_mismatch"] = await access_findings(database)
        from app.services.field_visit import recovery_findings as visit_findings

        result["field_visit_history_mismatch"] = await visit_findings(database)
        from app.services.verification_finding import (
            recovery_findings as finding_history,
        )

        result["verification_finding_history_mismatch"] = await finding_history(
            database
        )
        from app.services.compensation import recovery_findings as compensation_history

        result[
            "verification_compensation_history_mismatch"
        ] = await compensation_history(database)
        from app.services.publication import recovery_findings as publication_history

        result["listing_publication_history_mismatch"] = await publication_history(
            database
        )
        from app.services.visit_photo import recovery_findings as visit_photo_findings

        result["visit_photo_history_mismatch"] = await visit_photo_findings(database)
        from app.services.visit_photo_scan import (
            history_findings as visit_photo_scan_findings,
        )

        result["visit_photo_scan_history_mismatch"] = await visit_photo_scan_findings(
            database
        )
        from app.services.visit_photo_render import (
            history_findings as visit_render_findings,
        )

        result["visit_photo_render_history_mismatch"] = await visit_render_findings(
            database
        )
        from app.services.visit_photo_access import (
            history_findings as visit_access_findings,
        )

        result["visit_photo_access_history_mismatch"] = await visit_access_findings(
            database
        )
        result["area_observation_history_mismatch"] = await area_findings(database)
        result["evidence_render_history_mismatch"] = await evidence_render_findings(
            database
        )
        result["evidence_scan_history_mismatch"] = await evidence_scan_findings(
            database
        )
    async with engine.connect() as connection:
        for name in (
            "fsync",
            "full_page_writes",
            "synchronous_commit",
            "data_checksums",
            "listen_addresses",
            "port",
        ):
            result[name] = await connection.scalar(text(f"SHOW {name}"))
        if any(
            result[name] != "on"
            for name in ("fsync", "full_page_writes", "synchronous_commit")
        ):
            raise RuntimeError("Database durability settings require investigation.")
        for name, statement in {
            "unvalidated_constraints": "SELECT count(*) FROM pg_constraint c JOIN pg_namespace n "
            "ON n.oid=c.connamespace WHERE n.nspname='public' AND NOT c.convalidated",
            "invalid_indexes": "SELECT count(*) FROM pg_index i JOIN pg_class c "
            "ON c.oid=i.indrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='public' AND (NOT i.indisvalid OR NOT i.indisready)",
            "closed_owner_drafts": "SELECT count(*) FROM properties p JOIN users u ON u.id=p.owner_id "
            "WHERE u.status='closed' AND p.state='draft'",
            "unarchived_offers": "SELECT count(*) FROM rental_offers r JOIN properties p "
            "ON p.id=r.property_id WHERE p.state='archived' AND r.state<>'archived'",
            "unwithdrawn_availability": "SELECT count(*) FROM rental_availability a "
            "JOIN rental_offers r ON r.id=a.offer_id JOIN properties p ON p.id=r.property_id "
            "WHERE (p.state='archived' OR r.state='archived') AND a.state<>'withdrawn'",
            "availability_future_versions": "SELECT count(*) FROM rental_availability a "
            "JOIN rental_offers r ON r.id=a.offer_id JOIN properties p ON p.id=r.property_id "
            "WHERE a.property_version>p.version OR a.offer_version>r.version",
            "unarchived_review_requests": "SELECT count(*) FROM listing_reviews v "
            "JOIN properties p ON p.id=v.property_id WHERE p.state='archived' "
            "AND v.state<>'archived'",
            "review_offer_mismatch": "SELECT count(*) FROM listing_reviews v "
            "JOIN rental_offers r ON r.id=v.offer_id WHERE r.property_id<>v.property_id",
            "triage_event_mismatch": "SELECT count(*) FROM review_change_requests c "
            "JOIN review_events e ON e.property_id=c.property_id AND e.version=c.review_version "
            "WHERE e.action<>'submitted' OR e.context_digest<>c.context_digest",
            "assignment_source_mismatch": "SELECT count(*) FROM verification_assignment_events a "
            "JOIN review_events e ON e.property_id=a.property_id AND e.version=a.review_version "
            "WHERE e.action<>'submitted' OR e.context_digest<>a.context_digest",
            "assignment_event_mismatch": "SELECT count(*) FROM verification_assignments a "
            "LEFT JOIN verification_assignment_events e "
            "ON e.property_id=a.property_id AND e.version=a.version "
            "WHERE e.id IS NULL OR e.action<>a.state OR e.review_version<>a.review_version "
            "OR e.context_digest<>a.context_digest OR e.assignee_user_id<>a.assignee_user_id "
            "OR e.due_at IS DISTINCT FROM a.due_at OR EXISTS "
            "(SELECT 1 FROM verification_assignment_events later "
            "WHERE later.property_id=a.property_id AND later.version>a.version)",
            "unwithdrawn_assignments": "SELECT count(*) FROM verification_assignments a "
            "JOIN properties p ON p.id=a.property_id JOIN listing_reviews r ON r.property_id=p.id "
            "WHERE (p.state='archived' OR r.state<>'submitted') "
            "AND a.state IN ('assigned','accepted')",
            "location_event_mismatch": "SELECT count(*) FROM property_locations d "
            "JOIN properties p ON p.id=d.property_id LEFT JOIN property_location_events e "
            "ON e.property_id=d.property_id AND e.version=d.version "
            "WHERE e.id IS NULL OR e.actor_user_id<>p.owner_id OR e.property_version>p.version "
            "OR d.version>=p.version OR EXISTS (SELECT 1 FROM property_location_events later "
            "WHERE later.property_id=d.property_id AND later.version>d.version)",
            "details_event_mismatch": "SELECT count(*) FROM listing_details d "
            "JOIN properties p ON p.id=d.property_id LEFT JOIN listing_details_events e "
            "ON e.property_id=d.property_id AND e.version=d.version "
            "WHERE e.id IS NULL OR e.actor_user_id<>p.owner_id OR e.property_version>p.version "
            "OR d.version>=p.version OR EXISTS (SELECT 1 FROM listing_details_events later "
            "WHERE later.property_id=d.property_id AND later.version>d.version)",
            "unwithdrawn_photos": "SELECT count(*) FROM property_photos a JOIN properties p "
            "ON p.id=a.property_id WHERE p.state='archived' AND a.state='quarantined'",
            "disabled_account_sessions": "SELECT count(*) FROM auth_sessions s JOIN users u "
            "ON u.id=s.user_id WHERE u.status<>'active' AND s.revoked_at IS NULL",
            "non_argon2_passwords": "SELECT count(*) FROM users WHERE password_hash NOT LIKE '$argon2id$%'",
        }.items():
            result[name] = await connection.scalar(text(statement))
        result.update(await rejection_findings(connection))
        records = (
            await connection.execute(
                select(
                    PropertyPhoto.id,
                    PropertyPhoto.byte_size,
                    PropertyPhoto.content_digest,
                )
            )
        ).all()
        derivatives = (
            await connection.execute(
                select(
                    MediaJob.derivative_key,
                    MediaJob.derivative_bytes,
                    MediaJob.derivative_digest,
                ).where(MediaJob.derivative_key.is_not(None))
            )
        ).all()
        # Files deleted under the retention schedule are expected to be absent (decision 155).
        erased = set((await connection.execute(select(MediaErasure.path))).scalars())
    directory = quarantine_directory(settings)
    expected_names = set()
    missing = changed = 0
    for record in records:
        path = directory / f"{record.id.hex}.quarantine"
        if f"originals/{path.name}" in erased:
            continue
        expected_names.add(path.name)
        if not path.is_file() or path.is_symlink():
            missing += 1
        else:
            try:
                actual = file_record(path, 10 * 1024 * 1024)
                changed += (
                    actual.size != record.byte_size
                    or actual.sha256 != record.content_digest
                )
            except (OSError, ValueError):
                changed += 1
    result.update(
        photo_records=len(records),
        missing_originals=missing,
        changed_originals=changed,
        orphan_originals=sum(
            path.name not in expected_names for path in directory.glob("*.quarantine")
        ),
    )
    directory = derivative_directory(settings)
    expected_derivatives = set()
    missing_derivatives = changed_derivatives = 0
    for record in derivatives:
        path = directory / f"{record.derivative_key.hex}.webp"
        if f"derivatives/{path.name}" in erased:
            continue
        expected_derivatives.add(path.name)
        if not path.is_file() or path.is_symlink():
            missing_derivatives += 1
        else:
            with path.open("rb") as source:
                data = source.read(MAX_DERIVATIVE_BYTES + 1)
            if (
                len(data) != record.derivative_bytes
                or hashlib.sha256(data).hexdigest() != record.derivative_digest
            ):
                changed_derivatives += 1
    result.update(
        derivative_records=len(derivatives),
        missing_derivatives=missing_derivatives,
        changed_derivatives=changed_derivatives,
        orphan_derivatives=sum(
            path.name not in expected_derivatives for path in directory.glob("*.webp")
        ),
    )
    # Validate the complete private media inventory, including evidence and
    # crash orphans, even when this invocation does not request a snapshot.
    async with engine.connect() as connection:
        references = await media_references(connection)
    manifest = await asyncio.to_thread(inventory_media, settings, references)
    result["evidence_records"] = sum(
        name.startswith("evidence/") for name in references
    )
    result["orphan_evidence_files"] = sum(
        name.startswith("evidence/") and not item.referenced
        for name, item in manifest.files.items()
    )
    return result


def on_project_cluster(actual):
    return Path(actual).resolve() == (WORKSPACE / ".local/postgres/data").resolve()


@asynccontextmanager
async def fresh_restored_database(
    settings, backup, environment, binaries, *, keep=False
):
    """Restore a dump into a newly created dwellground_recovery_<hex> database.

    Never overwrites an existing database. The database is dropped afterwards unless
    keep is set and every check inside the block passed.
    """
    name = "dwellground_recovery_" + uuid.uuid4().hex[:12]
    url = make_url(settings.database_url.get_secret_value())
    admin = create_async_engine(
        url.set(database="postgres"), poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    restored = None
    created_oid = None
    kept = False
    try:
        async with admin.connect() as connection:
            if not on_project_cluster(
                await connection.scalar(text("SHOW data_directory"))
            ):
                raise RuntimeError("Refusing restore on a foreign cluster.")
            if await connection.scalar(
                text("SELECT oid FROM pg_database WHERE datname=:name"), {"name": name}
            ):
                raise RuntimeError(
                    "Refusing to overwrite an existing recovery database."
                )
            await connection.execute(
                text(f'CREATE DATABASE "{name}" TEMPLATE template0')
            )
            created_oid = await connection.scalar(
                text("SELECT oid FROM pg_database WHERE datname=:name"), {"name": name}
            )
        await asyncio.to_thread(
            run_pg,
            pg_program(binaries, "pg_restore"),
            [
                "--exit-on-error",
                "--no-owner",
                "--no-privileges",
                "--no-password",
                "-d",
                name,
                str(backup),
            ],
            {**environment, "PGDATABASE": name},
        )
        restored = create_async_engine(url.set(database=name), poolclass=NullPool)
        yield name, restored
        kept = keep
    finally:
        if restored is not None:
            await restored.dispose()
        try:
            if created_oid is not None and not kept:
                async with admin.connect() as connection:
                    actual = await connection.scalar(text("SHOW data_directory"))
                    oid = await connection.scalar(
                        text("SELECT oid FROM pg_database WHERE datname=:name"),
                        {"name": name},
                    )
                    if not on_project_cluster(actual) or oid != created_oid:
                        raise RuntimeError(
                            "Recovery database identity changed; refusing cleanup."
                        )
                    await connection.execute(text(f'DROP DATABASE "{name}"'))
        finally:
            await admin.dispose()


async def check_restored_history(restored):
    async with AsyncSession(restored) as database, database.begin():
        if await pilot_history_findings(database):
            raise RuntimeError(
                "Restored pilot decision history failed integrity checks."
            )
        if await evidence_policy_history_findings(database):
            raise RuntimeError(
                "Restored evidence policy history failed integrity checks."
            )
        if await evidence_history_findings(database):
            raise RuntimeError(
                "Restored evidence document history failed integrity checks."
            )
        if await evidence_scan_findings(database):
            raise RuntimeError(
                "Restored evidence scan history failed integrity checks."
            )
        if await evidence_render_findings(database):
            raise RuntimeError(
                "Restored evidence derivative history failed integrity checks."
            )
        if await area_findings(database):
            raise RuntimeError(
                "Restored area observation history failed integrity checks."
            )


def recorded_counts(directory, catalog):
    """Table/row counts the sealing drill recorded, cross-checked against the catalog."""
    path = directory / "audit.json"
    if not path.exists():
        return None
    file_record(path, 64 * 1024)  # a regular, bounded file
    try:
        drill = json.loads(path.read_text(encoding="utf-8"))["backup_restore"]
        counts = (int(drill["restored_tables"]), int(drill["restored_rows"]))
        digest = drill["backup_sha256"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("The snapshot's audit record is unreadable.") from None
    if digest != catalog.files["development.dump"].sha256:
        raise ValueError("The snapshot's audit record names a different dump.")
    return counts


async def restore_snapshot(settings, directory, environment, binaries, *, keep=False):
    """Restore a sealed snapshot into a fresh recovery database and drill folder."""
    started = time.monotonic()
    timings = {}
    catalog = await asyncio.to_thread(verify_snapshot, directory)
    recorded = recorded_counts(directory, catalog)
    timings["verify_seconds"] = round(time.monotonic() - started, 1)
    phase = time.monotonic()
    async with fresh_restored_database(
        settings, directory / "development.dump", environment, binaries, keep=keep
    ) as (name, restored):
        timings["database_restore_seconds"] = round(time.monotonic() - phase, 1)
        phase = time.monotonic()
        restored_fingerprint = await fingerprint(restored)
        counts = (
            len(restored_fingerprint),
            sum(item["rows"] for item in restored_fingerprint.values()),
        )
        if recorded is not None and counts != recorded:
            raise RuntimeError(
                "Restored table or row counts differ from the snapshot record."
            )
        await check_restored_history(restored)
        async with restored.connect() as connection:
            versions = set(
                (
                    await connection.execute(
                        text("SELECT version_num FROM alembic_version")
                    )
                )
                .scalars()
                .all()
            )
        timings["integrity_check_seconds"] = round(time.monotonic() - phase, 1)
        phase = time.monotonic()
        drill = fresh_drill_path()
        restored_manifest = await asyncio.to_thread(restore_media, directory, drill)
        async with restored.connect() as target:
            verify_restored_references(
                restored_manifest, await media_references(target)
            )
        timings["media_restore_seconds"] = round(time.monotonic() - phase, 1)
    timings["total_seconds"] = round(time.monotonic() - started, 1)
    return {
        "snapshot_artifacts_verified": True,
        "database_restore_exercised": True,
        "restored_tables": counts[0],
        "restored_rows": counts[1],
        "counts_match_snapshot_record": None if recorded is None else True,
        "history_integrity_checks": "passed",
        "schema_current": versions == migration_heads(),
        "restored_media_files": len(restored_manifest.files),
        "restored_media_references_match": True,
        "media_drill_id": drill.name,
        "recovery_database": name if keep else None,
        "recovery_database_kept": keep,
        "timings": timings,
    }


async def backup_restore(settings, engine, directory, environment, binaries):
    # The public CLI has already checked development DB ownership. The lock is
    # held through the dump/file capture and drill; never start API/worker here.
    async with locked_source(engine) as (connection, snapshot):
        return await capture_restore(
            settings, connection, snapshot, directory, environment, binaries
        )


async def capture_restore(
    settings, source_connection, snapshot, directory, environment, binaries
):
    expected = await connection_fingerprint(source_connection)
    references = await media_references(source_connection)
    manifest = await asyncio.to_thread(archive_media, settings, references, directory)
    source_count = await asyncio.to_thread(
        source_snapshot, directory, *configuration_args(settings)
    )
    backup = directory / "development.dump"
    await asyncio.to_thread(
        run_pg,
        pg_program(binaries, "pg_dump"),
        ["-Fc", "--no-password", "--snapshot", snapshot, "-f", str(backup)],
        environment,
    )
    backup.chmod(0o600)
    async with fresh_restored_database(settings, backup, environment, binaries) as (
        _,
        restored,
    ):
        if await fingerprint(restored) != expected:
            raise RuntimeError(
                "Restored row fingerprints differ from the quiescent snapshot."
            )
        await check_restored_history(restored)
        drill = fresh_drill_path()
        restored_manifest = await asyncio.to_thread(restore_media, directory, drill)
        async with restored.connect() as target:
            verify_restored_references(
                restored_manifest, await media_references(target)
            )
        if await asyncio.to_thread(inventory_media, settings, references) != manifest:
            raise RuntimeError("Media changed before the recovery drill finished.")
    # Do not emit completion here: heap/index checks and audit must finish.
    return {
        "source_files": source_count,
        "restored_tables": len(expected),
        "restored_rows": sum(item["rows"] for item in expected.values()),
        "row_fingerprints_match": True,
        "restored_media_files": len(manifest.files),
        "restored_media_bytes": sum(item.size for item in manifest.files.values()),
        "restored_media_references_match": True,
        "preserved_orphan_files": sum(
            not item.referenced for item in manifest.files.values()
        ),
        "media_drill_id": drill.name,
        "backup_sha256": file_record(backup).sha256,
    }


def snapshot_directory(value):
    directory = Path(value).resolve()
    local = WORKSPACE / ".local"  # read at call time: tests point it elsewhere
    roots = {(local / "recovery").resolve(), (local / "live-test/recovery").resolve()}
    if directory.parent not in roots or not all(
        root.is_relative_to(WORKSPACE / ".local") for root in roots
    ):
        raise ValueError("Select a direct project-owned recovery snapshot directory.")
    return directory


def pg_environment(url):
    return {
        **os.environ,
        "PGHOST": "127.0.0.1",
        "PGPORT": "15432",
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": url.database,
        "PGCONNECT_TIMEOUT": "5",
    }


async def main(arguments):
    live = getattr(arguments, "live_test", False)
    if live and (
        getattr(arguments, "restore_snapshot", None)
        or getattr(arguments, "verify_snapshot", None)
    ):
        raise ValueError(
            "--live-test applies to the audit and --backup-restore; restore and verify "
            "accept either kind of snapshot."
        )
    if getattr(arguments, "keep", False) and not getattr(
        arguments, "restore_snapshot", None
    ):
        raise ValueError("--keep applies only to --restore-snapshot.")
    if getattr(arguments, "restore_snapshot", None):
        directory = snapshot_directory(arguments.restore_snapshot)
        await asyncio.to_thread(verify_snapshot, directory)
        settings = Settings()
        if settings.database_url is None:
            raise RuntimeError(
                "Configure the project-owned development database first."
            )
        url = make_url(settings.database_url.get_secret_value())
        if (url.host, url.port, url.username) != ("127.0.0.1", 15432, "dwellground"):
            raise RuntimeError("Unexpected local database role.")
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            await assert_owned_staff_database(settings, engine)
        finally:
            await engine.dispose()
        result = await restore_snapshot(
            settings,
            directory,
            pg_environment(url),
            Path(arguments.pg_bin).resolve(),
            keep=arguments.keep,
        )
        print(json.dumps(result, indent=2))
        return
    if arguments.verify_snapshot:
        # Offline verification does not read configuration or open a DB connection.
        directory = snapshot_directory(arguments.verify_snapshot)
        verify_snapshot(directory)
        drill = fresh_drill_path()
        manifest = restore_media(directory, drill)
        print(
            json.dumps(
                {
                    "snapshot_artifacts_verified": True,
                    "restored_media_files": len(manifest.files),
                    "media_drill_id": drill.name,
                    "database_restore_exercised": False,
                },
                indent=2,
            )
        )
        return
    settings = live_target() if live else Settings()
    if settings.database_url is None:
        raise RuntimeError("Configure the project-owned development database first.")
    engine = create_async_engine(
        settings.database_url.get_secret_value(), poolclass=NullPool
    )
    try:
        result = await audit(settings, engine)
        url = make_url(settings.database_url.get_secret_value())
        if url.username != "dwellground":
            raise RuntimeError("Unexpected local database role.")
        binaries = Path(arguments.pg_bin).resolve()
        environment = pg_environment(url)
        directory = None
        if arguments.backup_restore:
            directory = (LIVE_SNAPSHOTS if live else SNAPSHOTS) / (
                datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                + "-"
                + uuid.uuid4().hex[:8]
            )
            directory.mkdir(parents=True)
            directory.chmod(0o700)
            result["snapshot_id"] = directory.name
            result["target"] = "live_test" if live else "development"
            result["backup_restore"] = await backup_restore(
                settings, engine, directory, environment, binaries
            )
        # Temporary extension is installed only in this guarded development DB;
        # remove it afterward if this audit created it. Never grant extra roles.
        async with engine.begin() as connection:
            existed = bool(
                await connection.scalar(
                    text("SELECT 1 FROM pg_extension WHERE extname='amcheck'")
                )
            )
            if not existed:
                await connection.execute(text("CREATE EXTENSION amcheck"))
        try:
            await asyncio.to_thread(
                run_pg,
                pg_program(binaries, "pg_amcheck"),
                [
                    "-d",
                    url.database,
                    "--no-password",
                    "--heapallindexed",
                    "--parent-check",
                    "--rootdescend",
                    "--checkunique",
                ],
                environment,
            )
            result["heap_index_check"] = "passed"
        finally:
            if not existed:
                async with engine.begin() as connection:
                    await connection.execute(text("DROP EXTENSION amcheck"))
        if directory is not None:
            await asyncio.to_thread(complete_clean_snapshot, directory, result)
            result["backup_restore"]["completion_catalog_verified"] = True
            (directory / "audit.json").write_text(
                json.dumps(result, indent=2), encoding="utf-8"
            )
        output = WORKSPACE / (
            ".cache/live-test-recovery-audit.json"
            if live
            else ".cache/recovery-audit.json"
        )
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))
        require_clean_audit(result)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--backup-restore", action="store_true")
    mode.add_argument("--verify-snapshot", metavar="DIRECTORY")
    mode.add_argument("--restore-snapshot", metavar="DIRECTORY")
    parser.add_argument(
        "--keep",
        action="store_true",
        help="with --restore-snapshot: keep the checked recovery database for switch-over",
    )
    parser.add_argument(
        "--live-test",
        action="store_true",
        help="audit or snapshot the separate live-test database instead (decision 169)",
    )
    # Windows installer location; on the Linux server, the PGDG package location.
    parser.add_argument(
        "--pg-bin",
        default=r"C:\Program Files\PostgreSQL\18\bin"
        if os.name == "nt"
        else "/usr/lib/postgresql/18/bin",
    )
    try:
        asyncio.run(main(parser.parse_args()))
    except (
        SQLAlchemyError,
        OSError,
        RuntimeError,
        ValueError,
        zipfile.BadZipFile,
        subprocess.TimeoutExpired,
    ) as error:
        print(
            f"Recovery audit did not complete ({type(error).__name__}); no credentials or row contents are printed.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
