"""Temporarily start the built web/API processes, verify the foundation, then stop them."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

WORKSPACE = Path(__file__).resolve().parents[1]
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def request(url: str):
    try:
        with urlopen(url, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except HTTPError as error:
        return error.code, error.read().decode("utf-8")


def wait_for(url: str, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                "A smoke-check server stopped before becoming available."
            )
        try:
            status, _ = request(url)
            if status == 200:
                return
        except (OSError, URLError):
            pass
        time.sleep(0.25)
    raise RuntimeError("A smoke-check server did not start within 60 seconds.")


@contextmanager
def temporary_servers(environment_overrides=None):
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is required for the web smoke check.")
    for port in (8100, 3000):
        with socket.socket() as connection:
            if connection.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(
                    f"Port {port} is occupied; no existing process was touched."
                )
    output_directory = WORKSPACE / ".cache" / "smoke"
    output_directory.mkdir(parents=True, exist_ok=True)
    processes = []
    environment = os.environ.copy()
    environment["NEXT_TELEMETRY_DISABLED"] = "1"
    environment.update(environment_overrides or {})
    with ExitStack() as files:
        try:
            api_log = files.enter_context(
                (output_directory / "api.log").open("w", encoding="utf-8")
            )
            web_log = files.enter_context(
                (output_directory / "web.log").open("w", encoding="utf-8")
            )
            api = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--app-dir",
                    "backend",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8100",
                    # Outlast the web proxy's idle connections so it never reuses
                    # one the API is closing (decision 164).
                    "--timeout-keep-alive",
                    "75",
                ],
                cwd=WORKSPACE,
                stdout=api_log,
                stderr=subprocess.STDOUT,
                env=environment,
                creationflags=NO_WINDOW,
            )
            processes.append(api)
            web = subprocess.Popen(
                [
                    node,
                    str(WORKSPACE / "frontend/node_modules/next/dist/bin/next"),
                    "start",
                    "--hostname",
                    "127.0.0.1",
                    "--port",
                    "3000",
                    # Outlast clients' idle connections so none is reused while the web
                    # server is closing it (decision 221, like 164 for the API).
                    "--keepAliveTimeout",
                    "120000",
                ],
                cwd=WORKSPACE / "frontend",
                stdout=web_log,
                stderr=subprocess.STDOUT,
                env=environment,
                creationflags=NO_WINDOW,
            )
            processes.append(web)
            wait_for("http://127.0.0.1:8100/api/v1/health/live", api)
            wait_for("http://127.0.0.1:3000", web)
            yield
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)


def main() -> None:
    with temporary_servers():
        for origin in ("http://127.0.0.1:8100", "http://127.0.0.1:3000"):
            status, body = request(f"{origin}/api/v1/health/ready")
            if status != 200 or json.loads(body)["status"] != "ready":
                raise RuntimeError("Database readiness or API forwarding failed.")
        _, page = request("http://127.0.0.1:3000")
        if "DWELLGROUND" not in page or "not available yet" not in page:
            raise RuntimeError("The frontend did not render the expected local shell.")
        _, schema = request("http://127.0.0.1:8100/api/v1/openapi.json")
        if set(json.loads(schema)["paths"]) != {
            "/api/v1/health/live",
            "/api/v1/health/ready",
            "/api/v1/auth/csrf",
            "/api/v1/auth/register",
            "/api/v1/auth/login",
            "/api/v1/auth/me",
            "/api/v1/auth/logout",
            "/api/v1/auth/logout-all",
            "/api/v1/auth/email-verification/request",
            "/api/v1/auth/email-verification/confirm",
            "/api/v1/auth/password-reset/request",
            "/api/v1/auth/password-reset/confirm",
            "/api/v1/auth/phone-verification",
            "/api/v1/auth/phone-verification/request",
            "/api/v1/auth/phone-verification/confirm",
            "/api/v1/auth/mfa/enrollment/start",
            "/api/v1/auth/mfa/enrollment/confirm",
            "/api/v1/auth/security",
            "/api/v1/auth/security/audit",
            "/api/v1/auth/closure-request",
            "/api/v1/auth/admin/accounts",
            "/api/v1/auth/verification-assignments",
            "/api/v1/auth/verification-assignments/verifiers",
            "/api/v1/auth/verification-assignments/{property_id}",
            "/api/v1/auth/verification-assignments/{property_id}/assign",
            "/api/v1/auth/verification-assignments/{property_id}/respond",
            "/api/v1/auth/verification-assignments/{property_id}/cancel",
            "/api/v1/auth/geography",
            "/api/v1/landlord/properties/{property_id}/location",
            "/api/v1/auth/admin/listing-reviews",
            "/api/v1/auth/admin/listing-reviews/{property_id}/reject",
            "/api/v1/auth/admin/listing-reviews/{property_id}",
            "/api/v1/auth/admin/listing-reviews/{property_id}/request-changes",
            "/api/v1/auth/admin/accounts/{user_id}/status",
            "/api/v1/auth/admin/accounts/{user_id}/events",
            "/api/v1/auth/landlord-enrollment",
            "/api/v1/landlord/properties",
            "/api/v1/landlord/properties/{property_id}",
            "/api/v1/landlord/properties/{property_id}/archive",
            "/api/v1/landlord/properties/{property_id}/events",
            "/api/v1/landlord/properties/{property_id}/rental-offer",
            "/api/v1/landlord/properties/{property_id}/availability",
            "/api/v1/landlord/properties/{property_id}/review",
            "/api/v1/landlord/properties/{property_id}/details",
            "/api/v1/landlord/properties/{property_id}/review/submit",
            "/api/v1/landlord/properties/{property_id}/review/withdraw",
            "/api/v1/landlord/properties/{property_id}/photos",
            "/api/v1/landlord/properties/{property_id}/photos/{request_id}/upload",
            "/api/v1/landlord/properties/{property_id}/photos/{photo_id}/remove",
            "/api/v1/landlord/properties/{property_id}/photos/{photo_id}/retry",
            "/api/v1/landlord/properties/{property_id}/photos/{photo_id}/preview",
        }:
            raise RuntimeError("Unexpected endpoints outside the authorized batches.")
        for page_path in (
            "/register",
            "/login",
            "/account",
            "/verify-email",
            "/forgot-password",
            "/reset-password",
            "/verify-phone",
            "/staff-setup",
            "/account/security",
            "/account/closure",
            "/account/administration",
            "/account/landlord",
            "/landlord/properties",
            "/landlord/properties/00000000-0000-4000-8000-000000000000/costs",
            "/landlord/properties/00000000-0000-4000-8000-000000000000/photos",
            "/landlord/properties/00000000-0000-4000-8000-000000000000/availability",
            "/landlord/properties/00000000-0000-4000-8000-000000000000/review",
            "/landlord/properties/00000000-0000-4000-8000-000000000000/details",
            "/account/listing-reviews",
            "/account/geography",
            "/account/verification-assignments",
            "/landlord/properties/00000000-0000-4000-8000-000000000000/location",
        ):
            if request(f"http://127.0.0.1:3000{page_path}")[0] != 200:
                raise RuntimeError("An authorized account screen did not load.")
        if request("http://127.0.0.1:3000/api/v1/auth/me")[0] != 401:
            raise RuntimeError("Anonymous account access was not rejected.")
        if request("http://127.0.0.1:3000/api/v1/landlord/properties")[0] != 401:
            raise RuntimeError("Anonymous property access was not rejected.")
        print(
            "PASS: web/account shells, API contract, PostgreSQL readiness, API forwarding, anonymous denial."
        )


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Smoke check failed: {error}. See .cache/smoke/ logs.", file=sys.stderr)
        sys.exit(1)
