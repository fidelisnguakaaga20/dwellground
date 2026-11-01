"""Synthetic protocol emulator for tests only. It performs NO malware scanning."""

import socketserver
import struct
import threading
from contextlib import contextmanager

VERSION = b"ClamAV 0.0.0-synthetic-test/0/Mon Oct 26 00:00:00 2026\0"


def exact(connection, size):
    content = bytearray()
    while len(content) < size:
        part = connection.recv(size - len(content))
        if not part:
            raise OSError("Interrupted synthetic scanner request")
        content.extend(part)
    return bytes(content)


@contextmanager
def synthetic_scanner(reply=lambda content: b"stream: OK\0", version=VERSION):
    scanned = []

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.settimeout(3)
            command = bytearray()
            while len(command) < 64:
                command.extend(exact(self.request, 1))
                if command.endswith(b"\0"):
                    break
            if command == b"zVERSION\0":
                self.request.sendall(version)
            elif command == b"zINSTREAM\0":
                content = bytearray()
                while True:
                    size = struct.unpack("!I", exact(self.request, 4))[0]
                    if size == 0:
                        break
                    if size > 65536 or len(content) + size > 10 * 1024 * 1024:
                        return
                    content.extend(exact(self.request, size))
                scanned.append(bytes(content))
                self.request.sendall(reply(bytes(content)))

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        allow_reuse_address = False

    server = Server(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], scanned
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
