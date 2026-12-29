"""Decision 195: encrypted nightly copies sealed on the server and kept on the laptop."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_live_recovery import live_tool
from tests.test_offsite_backup import NAME, PASSPHRASE, backup, make_snapshot

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("pull_backups", SCRIPTS / "pull_backups.py")
pull_tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pull_tool)


@pytest.fixture
def laptop(tmp_path, monkeypatch):
    keys = tmp_path / "keys"
    keys.mkdir()
    monkeypatch.setattr(pull_tool, "LOCAL", tmp_path / "laptop")
    monkeypatch.setattr(pull_tool, "PRIVATE", keys / "backup.key")
    monkeypatch.setattr(pull_tool, "PUBLIC", keys / "backup.pub")
    monkeypatch.setattr(pull_tool, "PASSPHRASE", keys / "passphrase.txt")
    (keys / "passphrase.txt").write_bytes(PASSPHRASE + b"\n")
    backup.keygen(keys / "backup.key", keys / "backup.pub", PASSPHRASE)
    snapshots = tmp_path / "recovery"
    snapshots.mkdir()
    monkeypatch.setattr(backup, "SNAPSHOTS", snapshots)
    server = tmp_path / "server"
    server.mkdir()
    backup.seal(make_snapshot(snapshots), keys / "backup.pub", server)
    return {"server": server}


def fake_server(server, tamper=False, seen=None):
    def run(command):
        if seen is not None:
            seen.append(command)
        if "sha256sum" in command:
            lines = [
                f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}"
                for path in sorted(server.glob("*.dgbk"))
            ]
            return ("\n".join(lines + ["0" * 64 + "  ../../etc/passwd"]) + "\n").encode()
        name = command.rsplit("/", 1)[-1]
        data = (server / name).read_bytes()
        return data[:-1] + bytes([data[-1] ^ 1]) if tamper else data

    return run


def test_pull_keeps_checked_copies_once_and_ignores_unexpected_names(laptop, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(
        pull_tool,
        "remote",
        lambda command, stdin=None: fake_server(laptop["server"], seen=seen)(command),
    )
    assert pull_tool.main(["pull"]) == 0
    assert [path.name for path in pull_tool.LOCAL.iterdir()] == [f"{NAME}.dgbk"]
    assert not any("passwd" in command for command in seen)
    assert "1 new copies; 1 kept" in capsys.readouterr().out
    # A second run downloads nothing again.
    seen.clear()
    assert pull_tool.main(["pull"]) == 0
    assert sum("cat" in command for command in seen) == 0
    shown = capsys.readouterr().out
    assert "0 new copies; 1 kept" in shown and PASSPHRASE.decode() not in shown


def test_pull_refuses_a_copy_changed_in_transit(laptop, monkeypatch, capsys):
    monkeypatch.setattr(
        pull_tool,
        "remote",
        lambda command, stdin=None: fake_server(laptop["server"], tamper=True)(command),
    )
    assert pull_tool.main(["pull"]) == 1
    assert "changed in transit" in capsys.readouterr().out
    assert list(pull_tool.LOCAL.iterdir()) == []


def test_nightly_backup_seals_a_copy_only_when_the_key_is_present(tmp_path, monkeypatch, capsys):
    tool = live_tool()
    report = {
        "snapshot_id": "20261108T000000Z-abcdef12",
        "backup_restore": {"restored_tables": 96, "restored_rows": 7, "restored_media_files": 2},
    }
    seen = []

    def finished(command, **options):
        seen.append(command)
        return SimpleNamespace(returncode=0, stdout=json.dumps(report), stderr="")

    monkeypatch.setattr(tool.subprocess, "run", finished)
    monkeypatch.setattr(tool, "OFFSITE_KEY", tmp_path / "missing.key")
    assert tool.main(["backup"]) == 0
    assert len(seen) == 1 and "No off-server backup key" in capsys.readouterr().out
    key = tmp_path / "offsite-public.key"
    key.write_text("unused")
    monkeypatch.setattr(tool, "OFFSITE_KEY", key)
    monkeypatch.setattr(tool, "OFFSITE", tmp_path / "offsite")
    seen.clear()
    assert tool.main(["backup"]) == 0
    assert [command[2] for command in seen[1:]] == ["seal", "prune"]
    assert seen[1][seen[1].index("--snapshot") + 1].endswith("20261108T000000Z-abcdef12")
    assert seen[2][-3:] == ["--keep-days", "7", "--apply"]

    def failed(command, **options):
        return SimpleNamespace(returncode=1, stdout="Refused: example", stderr="")

    with pytest.raises(RuntimeError, match="failed at seal"):
        monkeypatch.setattr(tool.subprocess, "run", failed)
        tool.seal_offsite("20261108T000000Z-abcdef12")


def test_remote_retries_a_failed_connection_but_not_a_refused_step(monkeypatch, capsys):
    calls = []
    codes = iter([255, 255, 0])

    def run(arguments, **options):
        calls.append(arguments)
        return SimpleNamespace(returncode=next(codes), stdout=b"ok")

    monkeypatch.setattr(pull_tool.subprocess, "run", run)
    monkeypatch.setattr(pull_tool, "ssh_program", lambda: "ssh")
    monkeypatch.setattr(pull_tool.time, "sleep", lambda seconds: None)
    assert pull_tool.remote("true") == b"ok"
    assert len(calls) == 3
    assert "trying again" in capsys.readouterr().out

    calls.clear()
    codes = iter([1])
    with pytest.raises(pull_tool.offsite_backup.Refused):
        pull_tool.remote("false")
    assert len(calls) == 1

    calls.clear()
    codes = iter([255] * pull_tool.TRIES)
    with pytest.raises(pull_tool.offsite_backup.Refused):
        pull_tool.remote("true")
    assert len(calls) == pull_tool.TRIES
