"""F30 third delivery: encrypted off-device backups of sealed snapshots (decision 159)."""

import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("offsite_backup", SCRIPTS / "offsite_backup.py")
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)

PASSPHRASE = b"correct horse battery staple"
NAME = "20261107T072629Z-44f3c244"
MARKER = b"synthetic-private-marker-7f3a"


@pytest.fixture
def place(tmp_path, monkeypatch):
    snapshots = tmp_path / "recovery"
    snapshots.mkdir()
    monkeypatch.setattr(backup, "SNAPSHOTS", snapshots)
    offsite = tmp_path / "offsite"
    offsite.mkdir()
    private, public = tmp_path / "keys" / "backup.key", tmp_path / "keys" / "backup.pub"
    private.parent.mkdir()
    backup.keygen(private, public, PASSPHRASE)
    return {"snapshots": snapshots, "offsite": offsite, "private": private, "public": public}


def make_snapshot(snapshots, name=NAME, large=False):
    directory = snapshots / name
    directory.mkdir()
    catalog = {}
    for artifact in sorted(backup.ARTIFACTS):
        data = MARKER + artifact.encode()
        if large and artifact == "development.dump":
            # Spans several chunks and ends exactly on a chunk boundary.
            data = (MARKER * (backup.CHUNK // len(MARKER) + 1))[: 3 * backup.CHUNK]
        (directory / artifact).write_bytes(data)
        catalog[artifact] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    (directory / "snapshot.json").write_text(json.dumps({"version": 1, "files": catalog}))
    (directory / "audit.json").write_text('{"result": "clean"}')
    return directory


def contents(directory):
    return {path.name: path.read_bytes() for path in sorted(directory.iterdir())}


@pytest.mark.parametrize("large", [False, True])
def test_round_trip_restores_identical_files_and_hides_contents(place, large):
    snapshot = make_snapshot(place["snapshots"], large=large)
    sealed = backup.seal(snapshot, place["public"], place["offsite"])
    archive = place["offsite"] / f"{NAME}.dgbk"
    assert sealed["archive"] == archive.name and archive.stat().st_size == sealed["bytes"]
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == sealed["sha256"]
    # Nothing readable leaves the server: no file contents, names or the snapshot index.
    raw = archive.read_bytes()
    assert MARKER not in raw and b"development.dump" not in raw and b"snapshot" not in raw
    assert [path.name for path in place["offsite"].iterdir()] == [archive.name]
    restored = backup.restore(archive, place["private"], PASSPHRASE)
    folder = place["snapshots"] / restored["restored"]
    assert restored["files"] == 8 and folder.name.startswith(f"restored-{NAME}-")
    assert contents(folder) == contents(snapshot)
    # Restored copies never look like fresh snapshots to the operations check.
    assert not backup.SNAPSHOT_NAME.fullmatch(folder.name)


def leftovers(snapshots):
    return sorted(path.name for path in snapshots.iterdir() if path.name != NAME)


def test_any_changed_byte_is_refused_and_nothing_is_kept(place):
    archive = (
        place["offsite"]
        / backup.seal(make_snapshot(place["snapshots"]), place["public"], place["offsite"])[
            "archive"
        ]
    )
    original = archive.read_bytes()
    for position in (5, backup.HEADER + 2, backup.HEADER + 40, len(original) - 1):
        damaged = bytearray(original)
        damaged[position] ^= 0x01
        archive.write_bytes(bytes(damaged))
        with pytest.raises(backup.Refused):
            backup.restore(archive, place["private"], PASSPHRASE)
        assert leftovers(place["snapshots"]) == []


def test_truncated_or_extended_backups_are_refused(place):
    archive = (
        place["offsite"]
        / backup.seal(
            make_snapshot(place["snapshots"], large=True), place["public"], place["offsite"]
        )["archive"]
    )
    original = archive.read_bytes()
    first_record = backup.HEADER + 4 + backup.MAX_RECORD
    for variant in (
        original[:first_record],  # cut exactly at a chunk boundary
        original[:-7],  # cut inside the last chunk
        original[: backup.HEADER],  # header only
        original + original[backup.HEADER :],  # chunks appended after the end
    ):
        archive.write_bytes(variant)
        with pytest.raises(backup.Refused):
            backup.restore(archive, place["private"], PASSPHRASE)
        assert leftovers(place["snapshots"]) == []


def test_wrong_key_or_passphrase_cannot_restore(place, tmp_path):
    archive = (
        place["offsite"]
        / backup.seal(make_snapshot(place["snapshots"]), place["public"], place["offsite"])[
            "archive"
        ]
    )
    with pytest.raises(backup.Refused, match="passphrase"):
        backup.restore(archive, place["private"], b"not the right passphrase")
    other = tmp_path / "other.key"
    backup.keygen(other, tmp_path / "other.pub", PASSPHRASE)
    with pytest.raises(backup.Refused, match="key does not match"):
        backup.restore(archive, other, PASSPHRASE)
    assert leftovers(place["snapshots"]) == []


def test_seal_refuses_unsafe_sources_and_destinations(place, tmp_path):
    snapshot = make_snapshot(place["snapshots"])
    with pytest.raises(backup.Refused, match="separate"):
        backup.seal(snapshot, place["public"], place["snapshots"])
    outside = tmp_path / NAME
    outside.mkdir()
    with pytest.raises(backup.Refused, match="directly inside"):
        backup.seal(outside, place["public"], place["offsite"])
    unsealed = place["snapshots"] / "20261107T000000Z-00000000"
    unsealed.mkdir()
    with pytest.raises(backup.Refused, match="not a sealed"):
        backup.seal(unsealed, place["public"], place["offsite"])
    (snapshot / "media.zip").write_bytes(b"changed after sealing")
    with pytest.raises(ValueError, match="integrity"):
        backup.seal(snapshot, place["public"], place["offsite"])
    assert list(place["offsite"].iterdir()) == []
    with pytest.raises(backup.Refused, match="public key"):
        backup.seal(snapshot, place["private"], place["offsite"])


def test_seal_never_overwrites_and_keygen_never_replaces_keys(place):
    snapshot = make_snapshot(place["snapshots"])
    backup.seal(snapshot, place["public"], place["offsite"])
    before = (place["offsite"] / f"{NAME}.dgbk").read_bytes()
    with pytest.raises(backup.Refused, match="already exists"):
        backup.seal(snapshot, place["public"], place["offsite"])
    assert (place["offsite"] / f"{NAME}.dgbk").read_bytes() == before
    key_before = place["private"].read_bytes()
    with pytest.raises(backup.Refused, match="already exists"):
        backup.keygen(place["private"], place["public"], PASSPHRASE)
    assert place["private"].read_bytes() == key_before
    assert b"ENCRYPTED PRIVATE KEY" in key_before


def test_short_passphrases_are_refused(tmp_path):
    short = tmp_path / "pass.txt"
    short.write_text("too short\n", encoding="utf-8")
    with pytest.raises(backup.Refused, match="at least 12"):
        backup.read_passphrase(short)
    short.write_text("long enough passphrase\r\n", encoding="utf-8")
    assert backup.read_passphrase(short) == b"long enough passphrase"


def test_restore_refuses_a_renamed_backup(place):
    archive = (
        place["offsite"]
        / backup.seal(make_snapshot(place["snapshots"]), place["public"], place["offsite"])[
            "archive"
        ]
    )
    renamed = archive.with_name("20261101T000000Z-11111111.dgbk")
    archive.rename(renamed)
    with pytest.raises(backup.Refused, match="do not match its file name"):
        backup.restore(renamed, place["private"], PASSPHRASE)
    assert leftovers(place["snapshots"]) == []


def test_prune_keeps_the_rolling_period_and_always_the_newest(place):
    folder = place["offsite"]
    names = [
        "20260901T010000Z-aaaaaaaa.dgbk",
        "20261001T010000Z-bbbbbbbb.dgbk",
        "20261003T010000Z-cccccccc.dgbk",
        "20261106T010000Z-dddddddd.dgbk",
    ]
    for name in names:
        (folder / name).write_bytes(b"x")
    (folder / "notes.txt").write_text("unrelated")
    moment = datetime(2026, 11, 7, tzinfo=UTC)
    dry = backup.prune(folder, 35, apply=False, moment=moment)
    assert dry == {"kept": 2, "expired": 2, "removed": False}
    assert len(list(folder.iterdir())) == 5
    backup.prune(folder, 35, apply=True, moment=moment)
    assert sorted(path.name for path in folder.iterdir()) == [*names[2:], "notes.txt"]
    # Even when every copy is old, the newest one stays.
    late = datetime(2027, 6, 1, tzinfo=UTC)
    assert backup.prune(folder, 35, apply=True, moment=late)["kept"] == 1
    assert sorted(path.name for path in folder.iterdir()) == [names[3], "notes.txt"]


def test_command_line_prints_no_secrets(place, tmp_path, capsys):
    snapshot = make_snapshot(place["snapshots"])
    passphrase = tmp_path / "pass.txt"
    passphrase.write_bytes(PASSPHRASE + b"\n")
    assert (
        backup.main(
            [
                "seal",
                "--snapshot",
                str(snapshot),
                "--public-key",
                str(place["public"]),
                "--destination",
                str(place["offsite"]),
            ]
        )
        == 0
    )
    archive = place["offsite"] / f"{NAME}.dgbk"
    assert (
        backup.main(
            [
                "restore",
                "--archive",
                str(archive),
                "--private-key",
                str(place["private"]),
                "--passphrase-file",
                str(passphrase),
            ]
        )
        == 0
    )
    assert backup.main(["prune", "--destination", str(place["offsite"])]) == 0
    assert (
        backup.main(
            [
                "restore",
                "--archive",
                str(archive),
                "--private-key",
                str(place["private"]),
                "--passphrase-file",
                str(tmp_path / "missing.txt"),
            ]
        )
        == 1
    )
    output = capsys.readouterr().out
    assert PASSPHRASE.decode() not in output and str(tmp_path) not in output
    assert "PRIVATE KEY" not in output and MARKER.decode() not in output
    assert "Refused: File error" in output


def test_verify_opens_a_backup_without_writing_and_refuses_damage(place, tmp_path):
    # Decision 195: the laptop proves every downloaded copy opens.
    archive = (
        place["offsite"]
        / backup.seal(
            make_snapshot(place["snapshots"], large=True), place["public"], place["offsite"]
        )["archive"]
    )
    assert backup.verify(archive, place["private"], PASSPHRASE) == {"snapshot": NAME, "files": 8}
    assert leftovers(place["snapshots"]) == []
    original = archive.read_bytes()
    damaged = bytearray(original)
    damaged[backup.HEADER + 40] ^= 0x01
    archive.write_bytes(bytes(damaged))
    with pytest.raises(backup.Refused):
        backup.verify(archive, place["private"], PASSPHRASE)
    archive.write_bytes(original[:-7])
    with pytest.raises(backup.Refused):
        backup.verify(archive, place["private"], PASSPHRASE)
    archive.write_bytes(original)
    other = tmp_path / "other.key"
    backup.keygen(other, tmp_path / "other.pub", PASSPHRASE)
    with pytest.raises(backup.Refused, match="key does not match"):
        backup.verify(archive, other, PASSPHRASE)
