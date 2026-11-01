import asyncio
import importlib.util
import json
import stat
import struct
import uuid
import zipfile
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import media_recovery as recovery


def recovery_script():
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "media_recovery_script", root / "scripts/recovery_audit.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "finding",
    [
        "rejection_event_mismatch",
        "rejected_request_without_decision",
        "rejection_event_without_reason",
        "pilot_history_mismatch",
        "evidence_policy_history_mismatch",
        "evidence_history_mismatch",
    ],
)
def test_rejection_audit_failure_prevents_snapshot_completion(finding, tmp_path, monkeypatch):
    script = recovery_script()
    counts = dict.fromkeys(script.INVARIANT_NAMES, 0)
    counts[finding] = 1
    sealed = []
    monkeypatch.setattr(script, "seal_snapshot", lambda path: sealed.append(path))
    with pytest.raises(RuntimeError, match="Audit findings"):
        script.complete_clean_snapshot(tmp_path, counts)
    assert sealed == []
    assert not (tmp_path / "snapshot.json").exists()


@pytest.fixture
def local_media(tmp_path, monkeypatch):
    directories = {kind: tmp_path / "live" / kind for kind in ("originals", "derivatives")}
    for directory in directories.values():
        directory.mkdir(parents=True)
    monkeypatch.setattr(recovery, "WORKSPACE", tmp_path)
    monkeypatch.setattr(recovery, "media_directories", lambda _: directories)
    snapshot = tmp_path / ".local/recovery" / "synthetic-snapshot"
    snapshot.mkdir(parents=True)
    original = directories["originals"] / f"{uuid.uuid4().hex}.quarantine"
    original.write_bytes(b"synthetic retained original with private metadata")
    derivative = directories["derivatives"] / f"{uuid.uuid4().hex}.webp"
    derivative.write_bytes(b"synthetic derivative")
    references = {
        f"originals/{original.name}": recovery.file_record(original),
        f"derivatives/{derivative.name}": recovery.file_record(derivative),
    }
    return SimpleNamespace(
        directories=directories,
        snapshot=snapshot,
        original=original,
        derivative=derivative,
        references=references,
        root=tmp_path,
    )


def capture(local_media):
    return recovery.archive_media(None, local_media.references, local_media.snapshot)


def complete(local_media):
    capture(local_media)
    for name in recovery.ARTIFACTS - {"media.zip", "media-manifest.json"}:
        (local_media.snapshot / name).write_bytes(b"synthetic private artifact")
    recovery.seal_snapshot(local_media.snapshot)


def replace_archive(local_media, transform):
    path = local_media.snapshot / "media.zip"
    with zipfile.ZipFile(path) as archive:
        members = [(item, archive.read(item)) for item in archive.infolist()]
    path.unlink()
    with zipfile.ZipFile(path, "x") as archive:
        transform(archive, members)


def test_capture_restores_exact_retained_and_orphan_bytes_without_changing_live_files(local_media):
    orphan = local_media.directories["originals"] / f"{uuid.uuid4().hex}.quarantine"
    orphan.write_bytes(b"synthetic uncertain-commit orphan")
    manifest = capture(local_media)
    orphan_name = f"originals/{orphan.name}"
    assert not manifest.files[orphan_name].referenced
    target = recovery.fresh_drill_path()
    restored = recovery.restore_media(local_media.snapshot, target)
    recovery.verify_restored_references(restored, local_media.references)
    assert restored == manifest
    for name, record in restored.files.items():
        assert recovery.file_record(target / name).sha256 == record.sha256
    assert local_media.original.read_bytes().startswith(b"synthetic retained original")
    assert orphan.read_bytes() == b"synthetic uncertain-commit orphan"
    assert (target / "media-restored.json").is_file()
    assert not (local_media.snapshot / "snapshot.json").exists()


@pytest.mark.parametrize("change", ["missing", "changed", "oversized", "unexpected", "directory"])
def test_bad_live_media_refuses_snapshot_and_never_deletes_originals(change, local_media):
    if change == "missing":
        local_media.original.unlink()
    elif change == "changed":
        local_media.original.write_bytes(b"changed synthetic bytes")
    elif change == "oversized":
        with local_media.original.open("wb") as output:
            output.truncate(recovery.MAX_ORIGINAL_BYTES + 1)
    elif change == "unexpected":
        (local_media.directories["originals"] / "private-name.png").write_bytes(b"unexpected")
    else:
        local_media.original.unlink()
        local_media.original.mkdir()
    with pytest.raises((ValueError, OSError)):
        capture(local_media)
    assert not (local_media.snapshot / "snapshot.json").exists()
    assert local_media.derivative.is_file()


def test_inventory_total_and_file_count_bounds_are_enforced(local_media, monkeypatch):
    monkeypatch.setattr(recovery, "MAX_TOTAL_BYTES", 1)
    with pytest.raises(ValueError):
        capture(local_media)
    monkeypatch.setattr(recovery, "MAX_TOTAL_BYTES", 1024)
    monkeypatch.setattr(recovery, "MAX_FILES", 1)
    with pytest.raises(ValueError):
        capture(local_media)


def test_regular_file_rejects_symlink_and_windows_reparse_points():
    for mode, attributes in ((stat.S_IFLNK, 0), (stat.S_IFREG, 0x400)):
        path = SimpleNamespace(
            lstat=lambda mode=mode, attributes=attributes: SimpleNamespace(
                st_mode=mode, st_file_attributes=attributes
            )
        )
        with pytest.raises(ValueError):
            recovery.regular_file(path)


def test_empty_installation_without_storage_directories_can_be_recovered(local_media):
    local_media.original.unlink()
    local_media.derivative.unlink()
    for directory in local_media.directories.values():
        directory.rmdir()
    recovery.archive_media(None, {}, local_media.snapshot)
    restored = recovery.restore_media(local_media.snapshot, recovery.fresh_drill_path())
    assert restored.files == {}


def test_empty_crash_orphan_is_preserved_without_becoming_a_photo_record(local_media):
    path = local_media.directories["originals"] / f"{uuid.uuid4().hex}.quarantine"
    path.touch()
    manifest = capture(local_media)
    name = f"originals/{path.name}"
    assert manifest.files[name].size == 0 and not manifest.files[name].referenced
    target = recovery.fresh_drill_path()
    recovery.restore_media(local_media.snapshot, target)
    assert (target / name).read_bytes() == b""


@pytest.mark.parametrize("change", ["count", "directory-size", "comment", "offset"])
def test_zip_directory_bounds_are_checked_before_parsing_members(change, local_media):
    capture(local_media)
    path = local_media.snapshot / "media.zip"
    with path.open("r+b") as output:
        output.seek(-22, 2)
        trailer = list(struct.unpack("<4s4H2LH", output.read(22)))
        if change == "count":
            trailer[3] = trailer[4] = recovery.MAX_FILES + 1
        elif change == "directory-size":
            trailer[5] = recovery.MAX_FILES * 200 + 1
        elif change == "comment":
            trailer[7] = 1
        else:
            trailer[6] += 1
        output.seek(-22, 2)
        output.write(struct.pack("<4s4H2LH", *trailer))
    target = recovery.fresh_drill_path()
    with pytest.raises(ValueError):
        recovery.restore_media(local_media.snapshot, target)
    assert not target.exists()


@pytest.mark.parametrize(
    "name",
    [
        "../escape",
        "/absolute",
        "originals/../escape",
        "originals\\bad.quarantine",
        "originals/private.png",
    ],
)
def test_manifest_rejects_paths_before_creating_any_drill(name, local_media):
    capture(local_media)
    document = {"version": 1, "files": {name: {"size": 1, "sha256": "a" * 64, "referenced": False}}}
    (local_media.snapshot / "media-manifest.json").write_text(json.dumps(document))
    target = recovery.fresh_drill_path()
    with pytest.raises(ValueError):
        recovery.restore_media(local_media.snapshot, target)
    assert not target.exists()


@pytest.mark.parametrize(
    "change",
    ["bool-size", "extra-field", "bad-digest", "oversized", "wrong-version", "duplicate-json"],
)
def test_malformed_manifest_is_rejected(change, local_media):
    manifest = capture(local_media).model_dump()
    name = next(iter(manifest["files"]))
    if change == "bool-size":
        manifest["files"][name]["size"] = True
    elif change == "extra-field":
        manifest["files"][name]["path"] = "frontend/public"
    elif change == "bad-digest":
        manifest["files"][name]["sha256"] = "X" * 64
    elif change == "oversized":
        manifest["files"][name]["size"] = recovery.MAX_ORIGINAL_BYTES + 1
    elif change == "wrong-version":
        manifest["version"] = 4
    content = json.dumps(manifest)
    if change == "duplicate-json":
        marker = f'"version": {manifest["version"]}'
        content = content.replace(marker, f"{marker}, {marker}", 1)
    (local_media.snapshot / "media-manifest.json").write_text(content)
    with pytest.raises(ValueError):
        recovery.restore_media(local_media.snapshot, recovery.fresh_drill_path())


@pytest.mark.parametrize(
    "change",
    [
        "duplicate",
        "extra",
        "missing",
        "symlink",
        "compressed",
        "size",
        "digest",
        "zip64",
        "member-comment",
    ],
)
def test_unsafe_or_corrupt_archive_never_receives_restoration_marker(change, local_media):
    capture(local_media)

    def changed(archive, members):
        for index, (item, data) in enumerate(members):
            if index == 0:
                if change == "missing":
                    continue
                if change == "symlink":
                    item.create_system = 3
                    item.external_attr = (stat.S_IFLNK | 0o777) << 16
                if change == "compressed":
                    item.compress_type = zipfile.ZIP_DEFLATED
                if change == "zip64":
                    item.extract_version = 45
                    item.extra = b"\x01\x00\x00\x00"
                if change == "member-comment":
                    item.comment = b"unexpected private metadata"
                if change == "size":
                    data += b"extra"
                if change == "digest":
                    data = b"x" * len(data)
            archive.writestr(item, data)
        if change == "extra":
            archive.writestr("../escape", b"synthetic")
        elif change == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate name"):
                archive.writestr(members[0][0], members[0][1])

    replace_archive(local_media, changed)
    target = recovery.fresh_drill_path()
    with pytest.raises(ValueError):
        recovery.restore_media(local_media.snapshot, target)
    assert not (target / "media-restored.json").exists()
    assert not (local_media.root / "escape").exists()
    assert local_media.original.is_file()


def test_restore_refuses_live_or_existing_destination(local_media):
    capture(local_media)
    with pytest.raises(ValueError):
        recovery.restore_media(local_media.snapshot, local_media.directories["originals"])
    target = recovery.fresh_drill_path()
    target.mkdir(parents=True)
    sentinel = target / "preserve.txt"
    sentinel.write_bytes(b"do not overwrite")
    with pytest.raises(FileExistsError):
        recovery.restore_media(local_media.snapshot, target)
    assert sentinel.read_bytes() == b"do not overwrite"


@pytest.mark.parametrize("change", ["missing", "changed", "incomplete"])
def test_artifact_catalog_detects_damage_and_incomplete_snapshots(change, local_media):
    complete(local_media)
    assert recovery.verify_snapshot(local_media.snapshot).version == 1
    target = local_media.snapshot / (
        "snapshot.json" if change == "incomplete" else "configuration.env"
    )
    if change in {"missing", "incomplete"}:
        target.unlink()
    else:
        target.write_bytes(b"x" * target.stat().st_size)
    with pytest.raises((ValueError, OSError)):
        recovery.verify_snapshot(local_media.snapshot)


def test_failed_completion_fsync_never_writes_success_marker(local_media, monkeypatch):
    capture(local_media)
    for name in recovery.ARTIFACTS - {"media.zip", "media-manifest.json"}:
        (local_media.snapshot / name).write_bytes(b"synthetic")

    def failed(*args):
        raise OSError("synthetic power interruption")

    monkeypatch.setattr(recovery.os, "fsync", failed)
    with pytest.raises(OSError):
        recovery.seal_snapshot(local_media.snapshot)
    assert not (local_media.snapshot / "snapshot.json").exists()


def test_failed_atomic_catalog_replacement_preserves_artifacts_and_removes_temporary_marker(
    local_media, monkeypatch
):
    capture(local_media)
    for name in recovery.ARTIFACTS - {"media.zip", "media-manifest.json"}:
        (local_media.snapshot / name).write_bytes(b"synthetic")

    def failed(*args):
        raise OSError("synthetic interrupted replacement")

    monkeypatch.setattr(recovery.os, "replace", failed)
    with pytest.raises(OSError):
        recovery.seal_snapshot(local_media.snapshot)
    assert not (local_media.snapshot / "snapshot.json").exists()
    assert not list(local_media.snapshot.glob("*.tmp"))
    assert (local_media.snapshot / "media.zip").is_file()


def test_restored_reference_comparison_cannot_promote_orphan_to_record(local_media):
    manifest = capture(local_media)
    for entry in manifest.files.values():
        entry.referenced = False
    with pytest.raises(ValueError):
        recovery.verify_restored_references(manifest, local_media.references)


def test_offline_verification_never_loads_settings_or_connects_to_database(
    local_media, monkeypatch, capsys
):
    complete(local_media)
    script = recovery_script()
    monkeypatch.setattr(script, "WORKSPACE", local_media.root)

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline verification opened configuration/database")

    monkeypatch.setattr(script, "Settings", forbidden)
    monkeypatch.setattr(script, "create_async_engine", forbidden)
    asyncio.run(script.main(Namespace(verify_snapshot=str(local_media.snapshot))))
    result = json.loads(capsys.readouterr().out)
    assert result["snapshot_artifacts_verified"] and not result["database_restore_exercised"]
    assert result["restored_media_files"] == 2
    assert "synthetic private artifact" not in str(result)


def test_offline_verification_refuses_foreign_directory_before_any_database_access(
    tmp_path, monkeypatch
):
    script = recovery_script()
    monkeypatch.setattr(script, "WORKSPACE", tmp_path)
    with pytest.raises(ValueError):
        asyncio.run(script.main(Namespace(verify_snapshot=str(tmp_path / "foreign"))))
