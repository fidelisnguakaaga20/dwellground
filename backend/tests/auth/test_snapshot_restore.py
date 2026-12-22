"""F30 fifth delivery: restore a sealed snapshot into a fresh recovery database."""

import json
import os
import shutil
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import BACKEND_DIRECTORY
from app.services import media_recovery as recovery
from tests.auth.test_lifecycle import administrator
from tests.auth.test_media import runtime
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration
BINARIES = Path(r"C:\Program Files\PostgreSQL\18\bin")
EMAIL = "snapshot-restore@example.com"


def environment_for(auth_env):
    url = make_url(auth_env.database_url.get_secret_value())
    return {
        **os.environ,
        "PGHOST": "127.0.0.1",
        "PGPORT": "15432",
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": "dwellground_auth_test",
        "PGCONNECT_TIMEOUT": "5",
    }


async def recovery_databases(auth_env):
    async with auth_env.engine.connect() as connection:
        return set(
            (
                await connection.execute(
                    text(
                        "SELECT datname FROM pg_database "
                        "WHERE datname LIKE 'dwellground_recovery_%'"
                    )
                )
            ).scalars()
        )


@pytest.fixture
async def sealed(auth_env, monkeypatch):
    """A sealed snapshot of the auth test database, as a nightly backup leaves it."""
    script = recovery_script()
    destination = auth_env.mailbox / "sealed-snapshot"
    destination.mkdir()
    drills = []

    def drill_path():
        drills.append(recovery.fresh_drill_path())
        return drills[-1]

    def synthetic_source(directory):
        for name in ("source.zip", "source-sha256.json", "configuration.env"):
            (directory / name).write_bytes(b"synthetic source/config fixture")
        return 1

    monkeypatch.setattr(script, "fresh_drill_path", drill_path)
    monkeypatch.setattr(script, "source_snapshot", synthetic_source)
    environment = environment_for(auth_env)
    try:
        async with auth_env.client() as client:
            await administrator(auth_env, client, EMAIL)
            settings = runtime(client)[1]
            drill = await script.backup_restore(
                settings, auth_env.engine, destination, environment, BINARIES
            )
            recovery.seal_snapshot(destination)
            (destination / "audit.json").write_text(
                json.dumps({"backup_restore": drill}), encoding="utf-8"
            )
            yield SimpleNamespace(
                script=script,
                directory=destination,
                settings=settings,
                environment=environment,
                drill=drill,
            )
    finally:
        expected_parent = (BACKEND_DIRECTORY.parent / ".local/recovery-drills").resolve()
        for path in drills:
            if path.exists():
                assert path.resolve().parent == expected_parent
                shutil.rmtree(path)


async def restore(sealed, **options):
    return await sealed.script.restore_snapshot(
        sealed.settings, sealed.directory, sealed.environment, BINARIES, **options
    )


async def test_sealed_snapshot_restores_into_a_fresh_database_and_is_timed(sealed, auth_env):
    before = await recovery_databases(auth_env)
    result = await restore(sealed)
    assert result["database_restore_exercised"] and result["snapshot_artifacts_verified"]
    assert result["restored_tables"] == sealed.drill["restored_tables"] == 101
    assert result["restored_rows"] == sealed.drill["restored_rows"]
    assert result["counts_match_snapshot_record"] is True
    assert result["history_integrity_checks"] == "passed"
    assert result["schema_current"] is True
    assert result["restored_media_files"] == sealed.drill["restored_media_files"]
    assert result["recovery_database"] is None and not result["recovery_database_kept"]
    assert set(result["timings"]) == {
        "verify_seconds",
        "database_restore_seconds",
        "integrity_check_seconds",
        "media_restore_seconds",
        "total_seconds",
    }
    assert all(value >= 0 for value in result["timings"].values())
    # Counts and timings only: no row contents, addresses or credentials.
    rendered = json.dumps(result)
    assert EMAIL not in rendered and "postgresql" not in rendered
    assert await recovery_databases(auth_env) == before


async def test_kept_recovery_database_holds_the_restored_rows(sealed, auth_env):
    before = await recovery_databases(auth_env)
    result = await restore(sealed, keep=True)
    name = result["recovery_database"]
    assert result["recovery_database_kept"] and name.startswith("dwellground_recovery_")
    assert await recovery_databases(auth_env) == before | {name}
    url = make_url(auth_env.database_url.get_secret_value())
    restored = create_async_engine(url.set(database=name), poolclass=NullPool)
    try:
        async with restored.connect() as connection:
            assert (
                await connection.scalar(
                    text("SELECT count(*) FROM users WHERE email = :email"), {"email": EMAIL}
                )
                == 1
            )
    finally:
        await restored.dispose()
        admin = create_async_engine(
            url.set(database="postgres"), poolclass=NullPool, isolation_level="AUTOCOMMIT"
        )
        try:
            async with admin.connect() as connection:
                await connection.execute(text(f'DROP DATABASE "{name}"'))
        finally:
            await admin.dispose()
    assert await recovery_databases(auth_env) == before


async def test_damaged_dump_is_refused_before_any_database_is_created(sealed, auth_env):
    before = await recovery_databases(auth_env)
    dump = sealed.directory / "development.dump"
    data = bytearray(dump.read_bytes())
    data[len(data) // 2] ^= 0xFF
    dump.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="integrity"):
        await restore(sealed, keep=True)
    assert await recovery_databases(auth_env) == before


@pytest.mark.parametrize(
    ("change", "error", "message"),
    [
        ("rows", RuntimeError, "counts differ"),
        ("digest", ValueError, "different dump"),
        ("unreadable", ValueError, "unreadable"),
    ],
)
async def test_audit_record_mismatch_is_refused_and_nothing_is_kept(
    change, error, message, sealed, auth_env
):
    before = await recovery_databases(auth_env)
    record = json.loads((sealed.directory / "audit.json").read_text(encoding="utf-8"))
    if change == "rows":
        record["backup_restore"]["restored_rows"] += 1
    elif change == "digest":
        record["backup_restore"]["backup_sha256"] = "0" * 64
    else:
        record = {"something": "else"}
    (sealed.directory / "audit.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(error, match=message):
        await restore(sealed, keep=True)
    assert await recovery_databases(auth_env) == before


async def test_missing_audit_record_still_restores_but_says_counts_were_not_compared(
    sealed, auth_env
):
    (sealed.directory / "audit.json").unlink()
    result = await restore(sealed)
    assert result["counts_match_snapshot_record"] is None
    assert result["restored_tables"] == 101


@pytest.mark.parametrize("phase", ["restore", "media"])
async def test_failed_restore_never_keeps_a_database(phase, sealed, auth_env, monkeypatch):
    before = await recovery_databases(auth_env)
    script = sealed.script
    original_run_pg = script.run_pg

    def interrupted(binary, arguments, environment):
        if binary.stem == "pg_restore":
            raise RuntimeError("synthetic recovery interruption")
        return original_run_pg(binary, arguments, environment)

    def failed_media(*args):
        raise RuntimeError("synthetic recovery interruption")

    if phase == "restore":
        monkeypatch.setattr(script, "run_pg", interrupted)
    else:
        monkeypatch.setattr(script, "restore_media", failed_media)
    with pytest.raises(RuntimeError, match="synthetic recovery interruption"):
        await restore(sealed, keep=True)
    assert await recovery_databases(auth_env) == before


def test_restore_cli_refuses_foreign_directory_before_reading_configuration(tmp_path, monkeypatch):
    script = recovery_script()
    monkeypatch.setattr(script, "WORKSPACE", tmp_path)

    def forbidden(*args, **kwargs):
        raise AssertionError("configuration was read")

    monkeypatch.setattr(script, "Settings", forbidden)
    for directory in (tmp_path / "foreign", tmp_path / ".local/recovery/a/b"):
        with pytest.raises(ValueError, match="direct project-owned"):
            script.asyncio.run(
                script.main(Namespace(restore_snapshot=str(directory), keep=False, pg_bin="."))
            )
    with pytest.raises(ValueError, match="--keep"):
        script.asyncio.run(
            script.main(Namespace(restore_snapshot=None, verify_snapshot=None, keep=True))
        )
