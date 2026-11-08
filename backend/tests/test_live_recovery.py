"""F30: the live-test database in recovery snapshots (decision 169)."""

import importlib.util
import json
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr
from sqlalchemy.engine import make_url

from app.core.config import Settings
from tests.test_media_recovery import recovery_script

WORKSPACE = Path(__file__).resolve().parents[2]
OWNER = "postgresql+asyncpg://dwellground:unused-b@127.0.0.1:15432/dwellground_live_test"


def live_tool():
    spec = importlib.util.spec_from_file_location(
        "live_test_backup_script", WORKSPACE / "scripts/live_test.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_live_snapshots_keep_the_live_test_settings_file():
    script = recovery_script()
    live = Settings.model_construct(environment="live_test")
    assert script.configuration_args(live) == (script.LIVE_ENV,)
    assert script.configuration_args(Settings.model_construct(environment="development")) == ()


def test_snapshot_folders_are_direct_children_of_either_recovery_folder(tmp_path):
    script = recovery_script()
    for root in (script.SNAPSHOTS, script.LIVE_SNAPSHOTS):
        assert script.snapshot_directory(root / "20261108T000000Z-abcdef12").parent == (
            root.resolve()
        )
    for bad in (
        tmp_path / "20261108T000000Z-abcdef12",
        script.LIVE_SNAPSHOTS / "nested" / "20261108T000000Z-abcdef12",
        WORKSPACE / ".local/live-test/20261108T000000Z-abcdef12",
    ):
        with pytest.raises(ValueError, match="recovery snapshot directory"):
            script.snapshot_directory(bad)


def test_database_tools_name_the_target_database():
    environment = recovery_script().pg_environment(make_url(OWNER))
    assert environment["PGDATABASE"] == "dwellground_live_test"
    assert environment["PGHOST"] == "127.0.0.1" and environment["PGPORT"] == "15432"


async def test_live_test_flag_is_only_for_the_audit_and_backup():
    script = recovery_script()
    for extra in ({"restore_snapshot": "x"}, {"verify_snapshot": "x"}):
        arguments = Namespace(live_test=True, keep=False, backup_restore=False, **extra)
        with pytest.raises(ValueError, match="accept either kind"):
            await script.main(arguments)


def test_live_target_needs_setup_first(monkeypatch, tmp_path):
    script = recovery_script()
    monkeypatch.setattr(script, "LIVE_ENV", tmp_path / "missing.env")
    with pytest.raises(RuntimeError, match="setup first"):
        script.live_target()
    partial = tmp_path / "live-test.env"
    partial.write_text("DWELLGROUND_ENVIRONMENT=live_test\n", encoding="utf-8")
    monkeypatch.setattr(script, "LIVE_ENV", partial)
    with pytest.raises(RuntimeError, match="setup first"):
        script.live_target()


async def test_live_audit_uses_the_live_test_guard(monkeypatch):
    script = recovery_script()
    calls = []

    async def live_guard(owner, engine):
        calls.append(owner.get_secret_value())
        raise RuntimeError("live guard ran")

    async def development_guard(settings, engine):
        raise AssertionError("the development guard must not run")

    monkeypatch.setattr(script, "assert_owned_live_test_database", live_guard)
    monkeypatch.setattr(script, "assert_owned_staff_database", development_guard)
    settings = Settings.model_construct(environment="live_test", database_url=SecretStr(OWNER))
    with pytest.raises(RuntimeError, match="live guard ran"):
        await script.audit(settings, None)
    assert calls == [OWNER]


def test_backup_prints_only_the_summary(monkeypatch, capsys):
    tool = live_tool()
    report = {
        "snapshot_id": "20261108T000000Z-abcdef12",
        "backup_restore": {"restored_tables": 91, "restored_rows": 7, "restored_media_files": 2},
    }
    seen = []

    def finished(command, **options):
        seen.append(command)
        return SimpleNamespace(returncode=0, stdout=json.dumps(report), stderr="")

    monkeypatch.setattr(tool.subprocess, "run", finished)
    assert tool.main(["backup"]) == 0
    assert seen[0][-2:] == ["--live-test", "--backup-restore"]
    shown = capsys.readouterr().out
    assert "20261108T000000Z-abcdef12" in shown and "91 tables, 7 rows, 2 files" in shown

    def failed(command, **options):
        return SimpleNamespace(
            returncode=1, stdout="", stderr="Recovery audit did not complete (RuntimeError)"
        )

    monkeypatch.setattr(tool.subprocess, "run", failed)
    with pytest.raises(RuntimeError, match=r"did not complete: Recovery audit"):
        tool.main(["backup"])
