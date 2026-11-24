"""Encrypt sealed recovery snapshots for off-device storage (F30 third delivery, decision 159).

A snapshot is encrypted to the founder's public key, so the machine that makes backups
can write them but never read them. Only the passphrase-protected private key, kept off
the server, can restore one. Every chunk is authenticated, so any change, reordering or
truncation is refused rather than restored. Nothing is uploaded: the destination is a
folder (in the pilot, one synchronised to a separate backup provider; locally, a
stand-in folder).

Development snapshots (.local/recovery) and live-test snapshots (.local/live-test/recovery,
decision 170) are both accepted; a restored copy goes back beside its own kind. Keep each
kind in its own destination folder so pruning and the operations check see one kind.

  keygen  --private-out FILE --public-out FILE [--passphrase-file FILE]
  seal    --snapshot DIR --public-key FILE --destination DIR
  restore --archive FILE --private-key FILE [--passphrase-file FILE]
  verify  --archive FILE --private-key FILE [--passphrase-file FILE]
  prune   --destination DIR [--keep-days 35] [--apply]

Prints names, counts and digests only, never keys, passphrases or file contents.
Exit 0 on success, 1 when a step was refused or failed.
"""

import argparse
import base64
import getpass
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.services.media_recovery import ARTIFACTS, MAX_TOTAL_BYTES, verify_snapshot
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

SNAPSHOTS = WORKSPACE / ".local/recovery"
LIVE_SNAPSHOTS = WORKSPACE / ".local/live-test/recovery"
MAGIC = b"DGBK\x01"
HEADER = len(MAGIC) + 32 + 16
CHUNK = 1024 * 1024
MAX_RECORD = CHUNK + 16
INFO = b"dwellground offsite backup v1"
SNAPSHOT_NAME = re.compile(r"(\d{8}T\d{6}Z)-[a-f0-9]{8}")
ARCHIVE_NAME = re.compile(r"(\d{8}T\d{6}Z)-[a-f0-9]{8}\.dgbk")
# snapshot.json lists the six artifacts; audit.json records the drill that sealed it.
CONTENTS = ("snapshot.json", "audit.json", *sorted(ARTIFACTS))
MINIMUM_PASSPHRASE = 12
MAX_INDEX = 64 * 1024


class Refused(Exception):
    """A step was refused; the message is safe to print."""


def read_passphrase(path, *, confirm=False):
    if path:
        value = Path(path).read_text(encoding="utf-8").rstrip("\r\n")
    else:
        value = getpass.getpass("Backup key passphrase: ")
        if confirm and getpass.getpass("Repeat the passphrase: ") != value:
            raise Refused("The passphrases did not match.")
    if len(value) < MINIMUM_PASSPHRASE:
        raise Refused(f"Use a passphrase of at least {MINIMUM_PASSPHRASE} characters.")
    return value.encode("utf-8")


def write_new(path, data, mode=0o600):
    """Create a file that must not exist yet, flushed to disk before returning."""
    descriptor = os.open(
        path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), mode
    )
    with os.fdopen(descriptor, "wb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())


def keygen(private_out, public_out, passphrase):
    private_out, public_out = Path(private_out), Path(public_out)
    if private_out.exists() or public_out.exists():
        raise Refused("A key file already exists there; nothing was overwritten.")
    key = X25519PrivateKey.generate()
    public = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    write_new(
        private_out,
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(passphrase),
        ),
    )
    write_new(public_out, base64.b64encode(public) + b"\n", 0o644)
    return fingerprint(public)


def fingerprint(public):
    return hashlib.sha256(public).hexdigest()[:16]


def load_public(path):
    try:
        raw = base64.b64decode(
            Path(path).read_text(encoding="ascii").strip(), validate=True
        )
        return X25519PublicKey.from_public_bytes(raw), raw
    except (ValueError, UnicodeDecodeError) as error:
        raise Refused("The public key file is not a backup public key.") from error


def load_private(path, passphrase):
    try:
        key = serialization.load_pem_private_key(Path(path).read_bytes(), passphrase)
    except (ValueError, TypeError) as error:
        raise Refused(
            "The private key could not be opened with that passphrase."
        ) from error
    if not isinstance(key, X25519PrivateKey):
        raise Refused("The private key file is not a backup private key.")
    return key


def derive(shared, salt, recipient, ephemeral):
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=INFO + recipient + ephemeral,
    ).derive(shared)


def nonce(counter, final):
    # STREAM construction: a counter plus a final-chunk flag, so chunks cannot be
    # reordered, dropped or cut off at a chunk boundary without detection.
    return counter.to_bytes(11, "big") + (b"\x01" if final else b"\x00")


def plaintext_parts(directory):
    """Yield the index and then each file's bytes, after checking every digest."""
    verify_snapshot(directory)
    entries = []
    for name in CONTENTS:
        path = directory / name
        if name == "audit.json" and not path.exists():
            continue
        data_size = path.stat().st_size
        entries.append({"name": name, "size": data_size, "sha256": digest_file(path)})
    if sum(item["size"] for item in entries) > 2 * MAX_TOTAL_BYTES + MAX_INDEX:
        raise Refused("The snapshot is larger than the backup bound.")
    index = json.dumps(
        {"version": 1, "snapshot": directory.name, "files": entries}, sort_keys=True
    ).encode("utf-8")
    yield struct.pack(">I", len(index)) + index
    for item in entries:
        with (directory / item["name"]).open("rb") as source:
            while data := source.read(CHUNK):
                yield data


def digest_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while data := source.read(CHUNK):
            digest.update(data)
    return digest.hexdigest()


def chunks(parts):
    """Regroup a byte stream into fixed-size chunks, marking the last one."""
    buffer = bytearray()
    for part in parts:
        buffer += part
        while len(buffer) > CHUNK:
            yield bytes(buffer[:CHUNK]), False
            del buffer[:CHUNK]
    yield bytes(buffer), True


def snapshot_roots():
    # Read at call time: tests point them elsewhere.
    return (SNAPSHOTS.resolve(), LIVE_SNAPSHOTS.resolve())


def check_snapshot(directory):
    directory = Path(directory)
    if not directory.is_dir() or directory.resolve().parent not in snapshot_roots():
        raise Refused(
            "Choose a snapshot folder directly inside .local/recovery or "
            ".local/live-test/recovery."
        )
    if (
        not SNAPSHOT_NAME.fullmatch(directory.name)
        or not (directory / "snapshot.json").is_file()
    ):
        raise Refused("That folder is not a sealed recovery snapshot.")
    return directory.resolve()


def check_destination(destination):
    destination = Path(destination)
    if not destination.is_dir():
        raise Refused("The destination folder does not exist.")
    resolved = destination.resolve()
    if any(resolved.is_relative_to(folder) for folder in snapshot_roots()):
        raise Refused(
            "The destination must be separate from the snapshots it protects."
        )
    return resolved


def seal(snapshot, public_key, destination):
    directory = check_snapshot(snapshot)
    target_folder = check_destination(destination)
    recipient, recipient_raw = load_public(public_key)
    target = target_folder / f"{directory.name}.dgbk"
    if target.exists():
        raise Refused("An encrypted copy of this snapshot already exists there.")
    ephemeral = X25519PrivateKey.generate()
    ephemeral_raw = ephemeral.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    salt = os.urandom(16)
    header = MAGIC + ephemeral_raw + salt
    cipher = AESGCM(
        derive(ephemeral.exchange(recipient), salt, recipient_raw, ephemeral_raw)
    )
    partial = target_folder / f".{directory.name}.{uuid.uuid4().hex}.partial"
    digest = hashlib.sha256(header)
    size = len(header)
    try:
        descriptor = os.open(
            partial,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
            0o600,
        )
        with os.fdopen(descriptor, "wb") as output:
            output.write(header)
            for counter, (data, final) in enumerate(chunks(plaintext_parts(directory))):
                record = cipher.encrypt(nonce(counter, final), data, header)
                framed = struct.pack(">I", len(record)) + record
                output.write(framed)
                digest.update(framed)
                size += len(framed)
            output.flush()
            os.fsync(output.fileno())
        if target.exists():
            raise Refused("An encrypted copy of this snapshot appeared meanwhile.")
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return {
        "archive": target.name,
        "bytes": size,
        "sha256": digest.hexdigest(),
        "key": fingerprint(recipient_raw),
    }


def records(source):
    header = source.read(HEADER)
    if len(header) != HEADER or not header.startswith(MAGIC):
        raise Refused("That file is not a DWELLGROUND encrypted backup.")
    yield header
    while True:
        prefix = source.read(4)
        if not prefix:
            return
        if len(prefix) != 4:
            raise Refused("The backup is cut off; nothing was restored.")
        (length,) = struct.unpack(">I", prefix)
        if not 16 <= length <= MAX_RECORD:
            raise Refused("The backup is damaged; nothing was restored.")
        record = source.read(length)
        if len(record) != length:
            raise Refused("The backup is cut off; nothing was restored.")
        yield record


def decrypted(archive, key):
    """Yield authenticated plaintext chunks; refuse tampering or truncation."""
    with Path(archive).open("rb") as source:
        stream = records(source)
        header = next(stream)
        ephemeral_raw = header[len(MAGIC) : len(MAGIC) + 32]
        salt = header[len(MAGIC) + 32 :]
        recipient_raw = key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        try:
            shared = key.exchange(X25519PublicKey.from_public_bytes(ephemeral_raw))
        except ValueError as error:
            raise Refused("The backup is damaged; nothing was restored.") from error
        cipher = AESGCM(derive(shared, salt, recipient_raw, ephemeral_raw))
        finished = False
        for counter, record in enumerate(stream):
            if finished:
                raise Refused(
                    "The backup has extra data after its end; nothing was restored."
                )
            try:
                data = cipher.decrypt(nonce(counter, False), record, header)
            except InvalidTag:
                try:
                    data = cipher.decrypt(nonce(counter, True), record, header)
                except InvalidTag as error:
                    raise Refused(
                        "The backup failed its integrity check or the key does not match; "
                        "nothing was restored."
                    ) from error
                finished = True
            yield data
        if not finished:
            raise Refused("The backup is cut off; nothing was restored.")


class Reader:
    """Read exact byte counts from the decrypted chunk stream."""

    def __init__(self, stream):
        self.stream = stream
        self.buffer = bytearray()

    def take(self, count):
        while len(self.buffer) < count:
            try:
                self.buffer += next(self.stream)
            except StopIteration:
                raise Refused(
                    "The backup contents are incomplete; nothing was restored."
                ) from None
        data = bytes(self.buffer[:count])
        del self.buffer[:count]
        return data

    def finish(self):
        for data in self.stream:
            self.buffer += data
        if self.buffer:
            raise Refused("The backup has unexpected contents; nothing was restored.")


def read_index(reader):
    (length,) = struct.unpack(">I", reader.take(4))
    if not 2 <= length <= MAX_INDEX:
        raise Refused("The backup index is damaged; nothing was restored.")
    try:
        index = json.loads(reader.take(length))
    except ValueError as error:
        raise Refused("The backup index is damaged; nothing was restored.") from error
    files = index.get("files") if isinstance(index, dict) else None
    snapshot = index.get("snapshot") if isinstance(index, dict) else None
    if (
        index.get("version") != 1
        or not isinstance(snapshot, str)
        or not isinstance(files, list)
    ):
        raise Refused("The backup index is damaged; nothing was restored.")
    if not SNAPSHOT_NAME.fullmatch(snapshot):
        raise Refused("The backup names an unexpected snapshot; nothing was restored.")
    names = [item.get("name") for item in files if isinstance(item, dict)]
    required = {"snapshot.json", *ARTIFACTS}
    if len(names) != len(files) or len(set(names)) != len(names):
        raise Refused("The backup index is damaged; nothing was restored.")
    if not required <= set(names) <= set(CONTENTS):
        raise Refused("The backup lists unexpected files; nothing was restored.")
    for item in files:
        if (
            not isinstance(item.get("size"), int)
            or not 0 <= item["size"] <= MAX_TOTAL_BYTES
            or not isinstance(item.get("sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
        ):
            raise Refused("The backup index is damaged; nothing was restored.")
    return snapshot, files


def restored_root(working):
    """Where a decrypted snapshot belongs: live-test ones beside live-test snapshots."""
    try:
        audit = json.loads((working / "audit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return SNAPSHOTS
    if isinstance(audit, dict) and audit.get("target") == "live_test":
        return LIVE_SNAPSHOTS
    return SNAPSHOTS


def restore(archive, private_key, passphrase):
    archive = Path(archive)
    if not archive.is_file() or not ARCHIVE_NAME.fullmatch(archive.name):
        raise Refused("Choose a .dgbk backup file made by this tool.")
    key = load_private(private_key, passphrase)
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    reader = Reader(decrypted(archive, key))
    snapshot, files = read_index(reader)
    if f"{snapshot}.dgbk" != archive.name:
        raise Refused(
            "The backup's contents do not match its file name; nothing was restored."
        )
    # Restored copies never use the snapshot name pattern, so they are not counted as
    # fresh backups by the operations check and never collide with the original.
    name = f"restored-{snapshot}-{uuid.uuid4().hex[:8]}"
    working = SNAPSHOTS / f".restoring-{uuid.uuid4().hex}"
    working.mkdir(mode=0o700)
    try:
        for item in files:
            digest = hashlib.sha256()
            descriptor = os.open(
                working / item["name"],
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                0o600,
            )
            with os.fdopen(descriptor, "wb") as output:
                remaining = item["size"]
                while remaining:
                    data = reader.take(min(CHUNK, remaining))
                    digest.update(data)
                    output.write(data)
                    remaining -= len(data)
                output.flush()
                os.fsync(output.fileno())
            if digest.hexdigest() != item["sha256"]:
                raise Refused(
                    "A restored file failed its digest check; nothing was restored."
                )
        reader.finish()
        try:
            verify_snapshot(working)
        except ValueError as error:
            raise Refused(
                "The restored snapshot failed its own checks; nothing was kept."
            ) from error
        folder = restored_root(working)
        folder.mkdir(parents=True, exist_ok=True)
        final = folder / name
        os.rename(working, final)
    finally:
        if working.exists():
            shutil.rmtree(working)
    return {
        "restored": final.name,
        "files": len(files),
        "snapshot": snapshot,
        "folder": ".local/live-test/recovery"
        if folder == LIVE_SNAPSHOTS
        else ".local/recovery",
    }


def verify(archive, private_key, passphrase):
    """Decrypt and check every file of a backup without writing anything."""
    archive = Path(archive)
    if not archive.is_file() or not ARCHIVE_NAME.fullmatch(archive.name):
        raise Refused("Choose a .dgbk backup file made by this tool.")
    key = load_private(private_key, passphrase)
    reader = Reader(decrypted(archive, key))
    snapshot, files = read_index(reader)
    if f"{snapshot}.dgbk" != archive.name:
        raise Refused("The backup's contents do not match its file name.")
    for item in files:
        digest = hashlib.sha256()
        remaining = item["size"]
        while remaining:
            data = reader.take(min(CHUNK, remaining))
            digest.update(data)
            remaining -= len(data)
        if digest.hexdigest() != item["sha256"]:
            raise Refused("A file in the backup failed its digest check.")
    reader.finish()
    return {"snapshot": snapshot, "files": len(files)}


def prune(destination, keep_days, apply, moment=None):
    """Remove encrypted copies older than the rolling period; always keep the newest."""
    folder = check_destination(destination)
    moment = moment or datetime.now(UTC)
    archives = []
    for path in folder.iterdir():
        match = ARCHIVE_NAME.fullmatch(path.name)
        if match and path.is_file() and not path.is_symlink():
            taken = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(
                tzinfo=UTC
            )
            archives.append((taken, path))
    archives.sort()
    cutoff = moment - timedelta(days=keep_days)
    expired = [path for taken, path in archives[:-1] if taken < cutoff]
    if apply:
        for path in expired:
            path.unlink()
    return {
        "kept": len(archives) - len(expired),
        "expired": len(expired),
        "removed": apply,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("keygen", help="Create the backup key pair once")
    make.add_argument("--private-out", required=True)
    make.add_argument("--public-out", required=True)
    make.add_argument("--passphrase-file")
    encrypt = commands.add_parser("seal", help="Encrypt one sealed snapshot")
    encrypt.add_argument("--snapshot", required=True)
    encrypt.add_argument("--public-key", required=True)
    encrypt.add_argument("--destination", required=True)
    back = commands.add_parser(
        "restore", help="Decrypt a backup beside its own kind of snapshot"
    )
    back.add_argument("--archive", required=True)
    back.add_argument("--private-key", required=True)
    back.add_argument("--passphrase-file")
    check = commands.add_parser("verify", help="Check a backup opens, writing nothing")
    check.add_argument("--archive", required=True)
    check.add_argument("--private-key", required=True)
    check.add_argument("--passphrase-file")
    expire = commands.add_parser("prune", help="Remove copies past the rolling period")
    expire.add_argument("--destination", required=True)
    expire.add_argument("--keep-days", type=int, default=35)
    expire.add_argument("--apply", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "keygen":
            passphrase = read_passphrase(arguments.passphrase_file, confirm=True)
            key = keygen(arguments.private_out, arguments.public_out, passphrase)
            print(f"Backup key pair created (public key fingerprint {key}).")
            print(
                "Keep the private key and its passphrase off the server, in two safe places."
            )
        elif arguments.command == "seal":
            result = seal(
                arguments.snapshot, arguments.public_key, arguments.destination
            )
            print(
                f"Encrypted {result['archive']}: {result['bytes']} bytes, sha256 "
                f"{result['sha256']}, key {result['key']}."
            )
        elif arguments.command == "verify":
            result = verify(
                arguments.archive,
                arguments.private_key,
                read_passphrase(arguments.passphrase_file),
            )
            print(
                f"Backup {result['snapshot']} opens and all {result['files']} files match."
            )
        elif arguments.command == "restore":
            passphrase = read_passphrase(arguments.passphrase_file)
            result = restore(arguments.archive, arguments.private_key, passphrase)
            print(
                f"Restored {result['files']} files of {result['snapshot']} into "
                f"{result['folder']}/{result['restored']}; every digest matched."
            )
            print(
                "Next: scripts/recovery_audit.py --restore-snapshot on that folder restores "
                "the database and media into a fresh recovery database and drill folder "
                "(add --keep to switch over to it). See docs/RUNBOOKS.md."
            )
        else:
            if arguments.keep_days < 1:
                raise Refused("Keep at least one day of backups.")
            result = prune(arguments.destination, arguments.keep_days, arguments.apply)
            verb = "Removed" if result["removed"] else "Would remove"
            print(
                f"{verb} {result['expired']} expired copies; keeping {result['kept']}."
            )
    except (Refused, OSError, ValueError) as error:
        if isinstance(error, Refused):
            message = str(error)
        elif isinstance(error, OSError):
            message = f"File error: {error.strerror}."
        else:
            message = "The snapshot failed its integrity checks; nothing was written."
        print(f"Refused: {message}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
