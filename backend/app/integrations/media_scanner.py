"""Explicit loopback ClamAV INSTREAM integration. No selectable fake/allow-all mode."""

import re
import socket
import struct
from time import monotonic

from app.core.config import Settings


class MediaFailure(Exception):
    def __init__(self, code: str, *, blocked=False, rejected=False, permanent=False):
        super().__init__(code)
        self.code = code
        self.blocked = blocked
        self.rejected = rejected
        self.permanent = permanent


def receive_record(connection, deadline):
    data = bytearray()
    while len(data) <= 512:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        connection.settimeout(remaining)
        part = connection.recv(513 - len(data))
        if not part:
            raise MediaFailure("scanner_protocol")
        data.extend(part)
        if b"\0" in data:
            record, rest = bytes(data).split(b"\0", 1)
            if rest:
                raise MediaFailure("scanner_protocol")
            return record
    raise MediaFailure("scanner_protocol")


def scan_bytes(settings: Settings, content: bytes) -> str:
    if settings.media_scanner != "clamav":
        raise MediaFailure("scanner_unconfigured", blocked=True)
    deadline = monotonic() + settings.media_scanner_timeout_seconds
    endpoint = ("127.0.0.1", settings.media_clamav_port)
    try:
        with socket.create_connection(
            endpoint, timeout=settings.media_scanner_timeout_seconds
        ) as connection:
            connection.sendall(b"zVERSION\0")
            version = receive_record(connection, deadline).decode("ascii")
            if (
                not re.fullmatch(r"ClamAV [A-Za-z0-9.+_-]+/[0-9]+/[A-Za-z0-9 :+_-]+", version)
                or len(version) > 160
            ):
                raise MediaFailure("scanner_protocol")
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        with socket.create_connection(endpoint, timeout=remaining) as connection:
            connection.sendall(b"zINSTREAM\0")
            for offset in range(0, len(content), 64 * 1024):
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError
                connection.settimeout(remaining)
                chunk = content[offset : offset + 64 * 1024]
                connection.sendall(struct.pack("!I", len(chunk)) + chunk)
            connection.sendall(struct.pack("!I", 0))
            reply = receive_record(connection, deadline)
        if reply == b"stream: OK":
            return version
        if reply.startswith(b"stream: ") and reply.endswith(b" FOUND"):
            raise MediaFailure("scan_rejected", rejected=True)
        raise MediaFailure("scanner_protocol")
    except OSError, UnicodeError:
        raise MediaFailure("scanner_unavailable") from None
