"""Private, bounded local media recovery; never extracts into application storage."""

import hashlib
import json
import os
import re
import stat
import struct
import uuid
import zipfile

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.core.config import BACKEND_DIRECTORY
from app.models.evidence import EvidenceDocument
from app.models.evidence_render import EvidenceDerivativePage
from app.models.media import MediaJob
from app.models.photo import PropertyPhoto
from app.models.retention import MediaErasure
from app.models.visit_photo import VisitPhoto
from app.models.visit_photo_render import VisitPhotoDerivative
from app.services.evidence import quarantine_directory as evidence_directory
from app.services.evidence_storage import derivative_directory as evidence_derivatives
from app.services.media import MAX_DERIVATIVE_BYTES, derivative_directory
from app.services.photo import quarantine_directory

WORKSPACE = BACKEND_DIRECTORY.parent
MAX_FILES = 10_000
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_ORIGINAL_BYTES = 10 * 1024 * 1024
ARTIFACTS = frozenset(
    {
        "source.zip",
        "source-sha256.json",
        "configuration.env",
        "development.dump",
        "media.zip",
        "media-manifest.json",
    }
)
MEDIA_NAME = re.compile(
    r"(?:(?:originals|evidence)/[a-f0-9]{32}\.quarantine|"
    r"(?:derivatives|evidence_derivatives)/[a-f0-9]{32}\.webp)"
)


class FileRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    size: int = Field(ge=0, le=MAX_TOTAL_BYTES)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class MediaRecord(FileRecord):
    referenced: bool


class MediaManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=1, le=3)
    files: dict[str, MediaRecord] = Field(max_length=MAX_FILES)

    @model_validator(mode="after")
    def bounded_names(self):
        if sum(item.size for item in self.files.values()) > MAX_TOTAL_BYTES:
            raise ValueError("Media exceeds the local recovery bound.")
        for name, item in self.files.items():
            if self.version == 1 and name.startswith("evidence/"):
                raise ValueError("Evidence members require a version 2 media manifest.")
            if self.version < 3 and name.startswith("evidence_derivatives/"):
                raise ValueError("Evidence derivatives require a version 3 media manifest.")
            limit = (
                MAX_DERIVATIVE_BYTES
                if name.split("/")[0] in {"derivatives", "evidence_derivatives"}
                else MAX_ORIGINAL_BYTES
            )
            if not MEDIA_NAME.fullmatch(name) or item.size > limit:
                raise ValueError("Invalid media member or size.")
        return self


class SnapshotCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=1, le=1)
    files: dict[str, FileRecord]

    @model_validator(mode="after")
    def exact_artifacts(self):
        if set(self.files) != ARTIFACTS:
            raise ValueError("Unexpected snapshot artifacts.")
        if any(item.size == 0 for item in self.files.values()):
            raise ValueError("Snapshot artifacts must be complete nonempty files.")
        if sum(item.size for item in self.files.values()) > 2 * MAX_TOTAL_BYTES:
            raise ValueError("Snapshot exceeds the local recovery bound.")
        return self


def regular_file(path):
    # Windows junctions/reparse points must not become implicit recovery sources.
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Recovery requires ordinary files.")
    return info


def file_record(path, limit=MAX_TOTAL_BYTES, *, allow_empty=False):
    before = regular_file(path)
    if not (0 if allow_empty else 1) <= before.st_size <= limit:
        raise ValueError("Recovery file size is outside bounds.")
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as source:
        while data := source.read(min(1024 * 1024, limit - count + 1)):
            count += len(data)
            if count > limit:
                raise ValueError("Recovery source grew beyond bounds.")
            digest.update(data)
    after = regular_file(path)
    if count != before.st_size or (before.st_ino, before.st_mtime_ns, before.st_size) != (
        after.st_ino,
        after.st_mtime_ns,
        after.st_size,
    ):
        raise ValueError("Recovery source changed while reading.")
    return FileRecord(size=count, sha256=digest.hexdigest())


def read_model(path, model, limit):
    regular_file(path)
    with path.open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Recovery manifest exceeds bounds.")

    # Reject duplicate JSON keys rather than accepting a different interpretation.
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate recovery manifest key.")
            result[key] = value
        return result

    return model.model_validate(json.loads(data, object_pairs_hook=unique))


def private_json(path, value):
    with path.open("x", encoding="utf-8") as output:
        path.chmod(0o600)
        json.dump(value, output, indent=2)
        output.flush()
        os.fsync(output.fileno())


async def media_references(connection):
    result = {}
    for row in await connection.execute(
        select(
            EvidenceDerivativePage.id,
            EvidenceDerivativePage.byte_size,
            EvidenceDerivativePage.content_digest,
        )
    ):
        result[f"evidence_derivatives/{row.id.hex}.webp"] = FileRecord(
            size=row.byte_size, sha256=row.content_digest
        )
    for row in await connection.execute(
        select(
            VisitPhotoDerivative.id,
            VisitPhotoDerivative.byte_size,
            VisitPhotoDerivative.content_digest,
        )
    ):
        name = f"evidence_derivatives/{row.id.hex}.webp"
        if name in result:
            raise ValueError("Private derivative references collide.")
        result[name] = FileRecord(size=row.byte_size, sha256=row.content_digest)
    for row in await connection.execute(
        select(EvidenceDocument.id, EvidenceDocument.byte_size, EvidenceDocument.content_digest)
    ):
        result[f"evidence/{row.id.hex}.quarantine"] = FileRecord(
            size=row.byte_size, sha256=row.content_digest
        )
    for row in await connection.execute(
        select(VisitPhoto.id, VisitPhoto.byte_size, VisitPhoto.content_digest)
    ):
        name = f"evidence/{row.id.hex}.quarantine"
        if name in result:
            raise ValueError("Private evidence references collide.")
        result[name] = FileRecord(size=row.byte_size, sha256=row.content_digest)
    for row in await connection.execute(
        select(PropertyPhoto.id, PropertyPhoto.byte_size, PropertyPhoto.content_digest)
    ):
        result[f"originals/{row.id.hex}.quarantine"] = FileRecord(
            size=row.byte_size, sha256=row.content_digest
        )
    for row in await connection.execute(
        select(
            MediaJob.derivative_key, MediaJob.derivative_bytes, MediaJob.derivative_digest
        ).where(MediaJob.derivative_key.is_not(None))
    ):
        result[f"derivatives/{row.derivative_key.hex}.webp"] = FileRecord(
            size=row.derivative_bytes, sha256=row.derivative_digest
        )
    return await without_erasures(connection, result)


async def without_erasures(connection, references):
    """Drops files deleted under the retention schedule; their records must match."""
    for row in await connection.execute(
        select(MediaErasure.path, MediaErasure.byte_size, MediaErasure.content_digest)
    ):
        expected = references.pop(row.path, None)
        if expected is None or expected != FileRecord(
            size=row.byte_size, sha256=row.content_digest
        ):
            raise ValueError("A scheduled deletion record does not match its file record.")
    return references


def media_directories(settings):
    return {
        "originals": quarantine_directory(settings),
        "derivatives": derivative_directory(settings),
        "evidence": evidence_directory(settings),
        "evidence_derivatives": evidence_derivatives(settings),
    }


def inventory_media(settings, references):
    files = {}
    total = 0
    for kind, directory in media_directories(settings).items():
        if not directory.exists():
            continue  # A fresh installation may have no media directories yet.
        for path in directory.iterdir():
            name = f"{kind}/{path.name}"
            if not MEDIA_NAME.fullmatch(name) or len(files) >= MAX_FILES:
                raise ValueError("Unexpected or excessive private media files.")
            total += regular_file(path).st_size
            if total > MAX_TOTAL_BYTES:
                raise ValueError("Media exceeds the local recovery bound.")
            record = file_record(
                path,
                MAX_DERIVATIVE_BYTES
                if kind in {"derivatives", "evidence_derivatives"}
                else MAX_ORIGINAL_BYTES,
                allow_empty=True,
            )
            if name in references and record != references[name]:
                raise ValueError("Stored media does not match its database reference.")
            files[name] = MediaRecord(**record.model_dump(), referenced=name in references)
    if not set(references) <= files.keys():
        raise ValueError("Referenced media is missing; snapshot refused.")
    return MediaManifest(version=3, files=files)


def archive_media(settings, references, destination):
    manifest = inventory_media(settings, references)
    directories = media_directories(settings)
    path = destination / "media.zip"
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        path.chmod(0o600)
        for name in sorted(manifest.files):
            kind, filename = name.split("/")
            source_path = directories[kind] / filename
            regular_file(source_path)
            expected = manifest.files[name]
            count, digest = 0, hashlib.sha256()
            with source_path.open("rb") as source, archive.open(name, "w") as output:
                while data := source.read(min(1024 * 1024, expected.size - count + 1)):
                    count += len(data)
                    if count > expected.size:
                        raise ValueError("Media grew during capture.")
                    digest.update(data)
                    output.write(data)
            if count != expected.size or digest.hexdigest() != expected.sha256:
                raise ValueError("Media changed during capture.")
    if inventory_media(settings, references) != manifest:
        raise ValueError("Media changed during capture; snapshot incomplete.")
    private_json(destination / "media-manifest.json", manifest.model_dump())
    return manifest


def seal_snapshot(directory):
    if (directory / "snapshot.json").exists():
        raise ValueError("Snapshot completion catalog already exists.")
    catalog = SnapshotCatalog(
        version=1, files={name: file_record(directory / name) for name in sorted(ARTIFACTS)}
    )
    for name in sorted(ARTIFACTS):
        with (directory / name).open("r+b") as artifact:
            os.fsync(artifact.fileno())
    temporary = directory / f"{uuid.uuid4().hex}.tmp"
    try:
        private_json(temporary, catalog.model_dump())
        os.replace(temporary, directory / "snapshot.json")
    finally:
        temporary.unlink(missing_ok=True)


def verify_snapshot(directory):
    catalog = read_model(directory / "snapshot.json", SnapshotCatalog, 16 * 1024)
    for name, expected in catalog.files.items():
        if file_record(directory / name) != expected:
            raise ValueError("Snapshot artifact integrity failed.")
    return catalog


def bounded_zip(path):
    """Check a no-comment/no-ZIP64 trailer before allocating a central directory."""
    info = regular_file(path)
    if not 22 <= info.st_size <= MAX_TOTAL_BYTES + MAX_FILES * 200 + 22:
        raise ValueError("Recovery archive exceeds bounds.")
    with path.open("rb") as source:
        source.seek(-22, os.SEEK_END)
        signature, disk, central_disk, entries_disk, entries, size, offset, comment = struct.unpack(
            "<4s4H2LH", source.read(22)
        )
    if (
        signature != b"PK\x05\x06"
        or disk != 0
        or central_disk != 0
        or comment != 0
        or entries != entries_disk
        or entries > MAX_FILES
        or size > MAX_FILES * 200
        or offset + size != info.st_size - 22
    ):
        raise ValueError("Unsafe recovery archive directory.")


def restore_media(directory, destination):
    """Verify and extract fixed UUID paths into a fresh isolated drill directory."""
    manifest = read_model(directory / "media-manifest.json", MediaManifest, 4 * 1024 * 1024)
    allowed = WORKSPACE / ".local/recovery-drills"
    # Require a direct, new child; resolve prevents symlink/junction traversal.
    target = destination.resolve()
    if target.parent != allowed.resolve() or not re.fullmatch(r"[a-f0-9]{32}", target.name):
        raise ValueError("Recovery target must be a fresh private drill directory.")
    if not allowed.resolve().is_relative_to(WORKSPACE.resolve() / ".local"):
        raise ValueError("Recovery root escaped the workspace.")
    bounded_zip(directory / "media.zip")
    with zipfile.ZipFile(directory / "media.zip") as archive:
        infos = archive.infolist()
        if len(infos) != len(manifest.files) or len({item.filename for item in infos}) != len(
            infos
        ):
            raise ValueError("Duplicate or unexpected recovery members.")
        for info in infos:
            expected = manifest.files.get(info.filename)
            mode = info.external_attr >> 16
            if (
                expected is None
                or info.file_size != expected.size
                or info.compress_type != zipfile.ZIP_STORED
                or info.extract_version > 20
                or info.extra
                or info.comment
                or info.flag_bits & 1
                or stat.S_IFMT(mode) not in {0, stat.S_IFREG}
            ):
                raise ValueError("Unsafe recovery archive member.")
        allowed.mkdir(parents=True, exist_ok=True)
        target.mkdir(mode=0o700)  # No exist_ok: never merge or overwrite a drill.
        for kind in ("originals", "derivatives", "evidence", "evidence_derivatives"):
            (target / kind).mkdir(mode=0o700)
        for info in infos:
            expected = manifest.files[info.filename]
            path = target / info.filename
            count = 0
            digest = hashlib.sha256()
            with archive.open(info) as source, path.open("xb") as output:
                path.chmod(0o600)
                while data := source.read(min(1024 * 1024, expected.size - count + 1)):
                    count += len(data)
                    if count > expected.size:
                        raise ValueError("Recovery member exceeds its declared size.")
                    digest.update(data)
                    output.write(data)
                output.flush()
                os.fsync(output.fileno())
            if count != expected.size or digest.hexdigest() != expected.sha256:
                raise ValueError("Restored media failed integrity checks.")
        private_json(target / "media-restored.json", {"version": 1, "files": len(infos)})
    return manifest


def verify_restored_references(manifest, references):
    captured = {
        name: FileRecord(size=item.size, sha256=item.sha256)
        for name, item in manifest.files.items()
        if item.referenced
    }
    if captured != references:
        raise ValueError("Restored media references differ from the restored database.")


def fresh_drill_path():
    return WORKSPACE / ".local/recovery-drills" / uuid.uuid4().hex
