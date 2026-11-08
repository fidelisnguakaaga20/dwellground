"""F30: off-device copies of live-test snapshots and the live-test operations check
(decision 170)."""

import importlib.util
import json
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_offsite_backup import NAME, PASSPHRASE, backup, contents, make_snapshot

WORKSPACE = Path(__file__).resolve().parents[2]
OWNER = "postgresql+asyncpg://dwellground:unused-c@127.0.0.1:15432/dwellground_live_test"


def script(name):
    spec = importlib.util.spec_from_file_location(
        f"{name}_live_ops", WORKSPACE / f"scripts/{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def places(tmp_path, monkeypatch):
    development, live = tmp_path / "recovery", tmp_path / "live-test" / "recovery"
    development.mkdir()
    live.mkdir(parents=True)
    monkeypatch.setattr(backup, "SNAPSHOTS", development)
    monkeypatch.setattr(backup, "LIVE_SNAPSHOTS", live)
    offsite = tmp_path / "offsite-live"
    offsite.mkdir()
    private, public = tmp_path / "keys" / "backup.key", tmp_path / "keys" / "backup.pub"
    private.parent.mkdir()
    backup.keygen(private, public, PASSPHRASE)
    return SimpleNamespace(
        development=development, live=live, offsite=offsite, private=private, public=public
    )


def live_snapshot(folder):
    snapshot = make_snapshot(folder)
    (snapshot / "audit.json").write_text(json.dumps({"result": "clean", "target": "live_test"}))
    return snapshot


def test_live_snapshots_seal_and_restore_beside_live_snapshots(places):
    snapshot = live_snapshot(places.live)
    backup.seal(snapshot, places.public, places.offsite)
    restored = backup.restore(places.offsite / f"{NAME}.dgbk", places.private, PASSPHRASE)
    assert restored["folder"] == ".local/live-test/recovery"
    folder = places.live / restored["restored"]
    assert contents(folder) == contents(snapshot)
    # Nothing lands among development snapshots, not even a working folder.
    assert list(places.development.iterdir()) == []


def test_development_snapshots_still_restore_beside_development_ones(places):
    snapshot = make_snapshot(places.development)
    backup.seal(snapshot, places.public, places.offsite)
    restored = backup.restore(places.offsite / f"{NAME}.dgbk", places.private, PASSPHRASE)
    assert restored["folder"] == ".local/recovery"
    assert (places.development / restored["restored"]).is_dir()
    assert list(places.live.iterdir()) == []


def test_destinations_must_be_separate_from_both_kinds_of_snapshot(places, tmp_path):
    snapshot = live_snapshot(places.live)
    inside = places.live / "copies"
    inside.mkdir()
    for destination in (places.live, inside, places.development):
        with pytest.raises(backup.Refused, match="separate"):
            backup.seal(snapshot, places.public, destination)
    elsewhere = tmp_path / "live-test" / NAME
    elsewhere.mkdir()
    with pytest.raises(backup.Refused, match="directly inside"):
        backup.seal(elsewhere, places.public, places.offsite)
    assert list(places.offsite.iterdir()) == []


def test_live_operations_check_needs_setup_first(monkeypatch, tmp_path):
    check = script("ops_check")
    monkeypatch.setattr(check, "LIVE_ENV", tmp_path / "missing.env")
    with pytest.raises(RuntimeError, match="setup first"):
        check.live_owner()
    partial = tmp_path / "live-test.env"
    partial.write_text("DWELLGROUND_ENVIRONMENT=live_test\n", encoding="utf-8")
    monkeypatch.setattr(check, "LIVE_ENV", partial)
    with pytest.raises(RuntimeError, match="setup first"):
        check.live_owner()
    partial.write_text(f"DWELLGROUND_MIGRATION_DATABASE_URL={OWNER}\n", encoding="utf-8")
    assert check.live_owner().get_secret_value() == OWNER


def arguments(**values):
    defaults = dict(
        live_test=True, test_database=False, no_backups=False, offsite=None, api=None, json=True
    )
    return Namespace(**{**defaults, **values})


async def test_live_operations_check_uses_the_live_test_guard(monkeypatch, tmp_path):
    check = script("ops_check")
    env = tmp_path / "live-test.env"
    env.write_text(f"DWELLGROUND_MIGRATION_DATABASE_URL={OWNER}\n", encoding="utf-8")
    monkeypatch.setattr(check, "LIVE_ENV", env)
    seen = []

    async def live_guard(owner, engine):
        seen.append(owner.get_secret_value())
        raise RuntimeError("live guard ran")

    async def development_guard(settings, engine):
        raise AssertionError("the development guard must not run")

    monkeypatch.setattr(check, "assert_owned_live_test_database", live_guard)
    monkeypatch.setattr(check, "assert_owned_staff_database", development_guard)
    # The development settings are never read for the live check.
    monkeypatch.setattr(check, "Settings", None)
    with pytest.raises(RuntimeError, match="live guard ran"):
        await check.run(arguments())
    assert seen == [OWNER]
    with pytest.raises(ValueError, match="either --live-test or --test-database"):
        await check.run(arguments(test_database=True))


def test_live_operations_check_counts_live_snapshots_only():
    check = script("ops_check")
    assert check.LIVE_SNAPSHOTS == WORKSPACE / ".local/live-test/recovery"
    assert check.SNAPSHOTS == WORKSPACE / ".local/recovery"


def test_health_runs_the_live_check_through_loopback(monkeypatch):
    tool = script("live_test")
    seen = []

    def finished(command, **options):
        seen.append(command)
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(tool.subprocess, "run", finished)
    assert tool.main(["health"]) == 1
    assert seen[0][-3:] == ["--live-test", "--api", "http://127.0.0.1:8000"]
    assert tool.main(["health", "--offsite", "D:/copies"]) == 1
    assert seen[1][-2:] == ["--offsite", "D:/copies"]
