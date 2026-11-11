"""Run browser checks only against synthetic records in the guarded auth test DB."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from app.services.mfa import provision_staff
from database_roles import apply as prepare_application_role
from smoke_check import temporary_servers
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from tests.auth.support import (
    assert_owned_auth_database,
    clear_auth_records,
    migrate,
)
from tests.media_scanner_fixture import synthetic_scanner


@contextmanager
def synthetic_media_worker(overrides):
    """Worker still guards the test DB; the scanner emulator is test-only."""
    environment = {**os.environ, **overrides}
    log_path = WORKSPACE / ".cache/browser-media-worker.log"
    with log_path.open("w", encoding="utf-8") as output:
        process = subprocess.Popen(
            [
                sys.executable,
                str(WORKSPACE / "scripts/media_worker.py"),
                "--test-database",
                "--poll-seconds",
                "1",
            ],
            cwd=WORKSPACE,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


async def prepare(clean_only=False):
    configured = Settings()
    secret = configured.auth_test_database_url
    if secret is None:
        raise RuntimeError(
            "Start the local database helper to configure the auth test database."
        )
    engine = create_async_engine(secret.get_secret_value(), poolclass=NullPool)
    try:
        await assert_owned_auth_database(engine, secret)
        if not clean_only:
            await migrate(secret, "upgrade", "head")
        await clear_auth_records(engine)
    finally:
        await engine.dispose()
    return secret


async def seed_staff(secret, mailbox):
    engine = create_async_engine(secret.get_secret_value(), poolclass=NullPool)
    try:
        await assert_owned_auth_database(engine, secret)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as database, database.begin():
            for email, filename, role in (
                (
                    "browser-evidence-policy-staff@example.com",
                    "evidence-policy-staff-invite.json",
                    "privileged_administrator",
                ),
                (
                    "browser-pilot-staff@example.com",
                    "pilot-staff-invite.json",
                    "privileged_administrator",
                ),
                (
                    "browser-assignment-admin@example.com",
                    "assignment-admin-invite.json",
                    "administrator",
                ),
                (
                    "browser-visit-photo-admin@example.com",
                    "visit-photo-admin-invite.json",
                    "administrator",
                ),
                (
                    "browser-visit-photo-verifier@example.com",
                    "visit-photo-verifier-invite.json",
                    "property_verifier",
                ),
                (
                    "browser-visit-photo-policy@example.com",
                    "visit-photo-policy-invite.json",
                    "privileged_administrator",
                ),
                (
                    "browser-assignment-verifier@example.com",
                    "assignment-verifier-invite.json",
                    "property_verifier",
                ),
                (
                    "browser-rejection-staff@example.com",
                    "rejection-staff-invite.json",
                    "administrator",
                ),
                (
                    "browser-access-policy@example.com",
                    "access-policy-staff-invite.json",
                    "privileged_administrator",
                ),
                ("browser-staff@example.com", "staff-invite.json", "administrator"),
                (
                    "browser-a11y-privileged@example.com",
                    "a11y-privileged-invite.json",
                    "privileged_administrator",
                ),
                (
                    "browser-a11y-admin@example.com",
                    "a11y-admin-invite.json",
                    "administrator",
                ),
                (
                    "browser-a11y-verifier@example.com",
                    "a11y-verifier-invite.json",
                    "property_verifier",
                ),
                (
                    "browser-a11y-reporter@example.com",
                    "a11y-reporter-invite.json",
                    "field_reporter",
                ),
                (
                    "browser-area-reporter@example.com",
                    "area-reporter-invite.json",
                    "field_reporter",
                ),
                (
                    "browser-area-admin@example.com",
                    "area-admin-invite.json",
                    "administrator",
                ),
                (
                    "browser-area-geography@example.com",
                    "area-geography-invite.json",
                    "privileged_administrator",
                ),
                (
                    "browser-lifecycle-staff@example.com",
                    "lifecycle-staff-invite.json",
                    "administrator",
                ),
                (
                    "browser-triage-staff@example.com",
                    "triage-staff-invite.json",
                    "administrator",
                ),
                (
                    "browser-geography-staff@example.com",
                    "geography-staff-invite.json",
                    "privileged_administrator",
                ),
            ):
                token = await provision_staff(
                    database,
                    email=email,
                    full_name="Synthetic Browser Staff",
                    password="Synthetic browser staff passphrase 2026!",
                    role=role,
                )
                artifact = mailbox / filename
                artifact.write_text(
                    json.dumps({"email": email, "bootstrap_token": token}),
                    encoding="utf-8",
                )
                artifact.chmod(0o600)
    finally:
        await engine.dispose()


def main() -> None:
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is required.")
    secret = asyncio.run(prepare())
    environment = os.environ.copy()
    environment["PLAYWRIGHT_BROWSERS_PATH"] = str(WORKSPACE / ".cache/ms-playwright")
    # Use the installed, isolated headless Edge browser; no user profile is opened.
    environment.setdefault("PLAYWRIGHT_CHANNEL", "msedge")
    (WORKSPACE / ".cache").mkdir(exist_ok=True)
    mailbox = TemporaryDirectory(prefix="browser-mail-", dir=WORKSPACE / ".cache")
    environment["DWELLGROUND_TEST_MAILBOX"] = mailbox.name
    environment["DWELLGROUND_TEST_SMS_MAILBOX"] = str(Path(mailbox.name) / "sms")
    from tests.evidence_fixtures import pdf

    (Path(mailbox.name) / "synthetic-evidence.pdf").write_bytes(pdf())
    from tests.photo_fixtures import picture

    (Path(mailbox.name) / "synthetic-review-photo.png").write_bytes(picture())
    # The API and worker run as the least-privilege application role, which cannot
    # change the schema; setup and cleanup keep using the owner (decision 160).
    application = asyncio.run(prepare_application_role())
    overrides = {
        "DWELLGROUND_DATABASE_URL": application.get_secret_value(),
        "DWELLGROUND_AUTH_COOKIE_SECURE": "false",
        "DWELLGROUND_AUTH_ALLOWED_ORIGINS": '["http://127.0.0.1:3000","http://127.0.0.1:8100"]',
        "DWELLGROUND_LOCAL_MAILBOX": mailbox.name,
        "DWELLGROUND_LOCAL_SMS_MAILBOX": str(Path(mailbox.name) / "sms"),
        "DWELLGROUND_LOCAL_PHOTO_QUARANTINE": str(Path(mailbox.name) / "photos"),
        "DWELLGROUND_LOCAL_PHOTO_DERIVATIVES": str(Path(mailbox.name) / "derivatives"),
        "DWELLGROUND_ENVIRONMENT": "test",
        "DWELLGROUND_EVIDENCE_SYNTHETIC_INTAKE": "true",
        "DWELLGROUND_EVIDENCE_SYNTHETIC_ACCESS": "true",
        "DWELLGROUND_FIELD_VISITS_SYNTHETIC": "true",
        "DWELLGROUND_FIELD_FINDINGS_SYNTHETIC": "true",
        "DWELLGROUND_VISIT_PHOTOS_SYNTHETIC": "true",
        "DWELLGROUND_VISIT_PHOTO_SYNTHETIC_ACCESS": "true",
        "DWELLGROUND_AREA_OBSERVATIONS_SYNTHETIC": "true",
        "DWELLGROUND_LOCAL_EVIDENCE_QUARANTINE": str(Path(mailbox.name) / "evidence"),
        "DWELLGROUND_LOCAL_EVIDENCE_DERIVATIVES": str(
            Path(mailbox.name) / "evidence-derivatives"
        ),
        "DWELLGROUND_AUTH_LINK_ORIGIN": "http://127.0.0.1:3000",
        # Browser journeys create more synthetic accounts/actions than a normal
        # user; default quota behavior remains covered by backend security tests.
        "DWELLGROUND_AUTH_REGISTER_IP_LIMIT": "100",
        "DWELLGROUND_AUTH_CSRF_IP_LIMIT": "1000",
        # All journeys share one loopback address; the accessibility journey
        # alone activates four staff accounts (decision 175).
        "DWELLGROUND_AUTH_MFA_ENROLL_IP_LIMIT": "100",
        "DWELLGROUND_AUTH_MFA_CONFIRM_IP_LIMIT": "100",
    }
    try:
        asyncio.run(seed_staff(secret, Path(mailbox.name)))
        with synthetic_scanner() as (scanner_port, _):
            # No fake scanner setting exists in the application. Only this
            # guarded test process owns the emulator and its random loopback port.
            overrides["DWELLGROUND_MEDIA_SCANNER"] = "clamav"
            overrides["DWELLGROUND_MEDIA_CLAMAV_PORT"] = str(scanner_port)
            with (
                synthetic_media_worker(overrides) as worker,
                temporary_servers(overrides),
            ):
                # Optional Playwright file/filter arguments for focused runs;
                # the release check passes none and runs every journey.
                run_browser(node, environment, sys.argv[1:])
                if worker.poll() is not None:
                    raise RuntimeError(
                        "The synthetic media worker stopped during browser checks."
                    )
    finally:
        try:
            asyncio.run(prepare(clean_only=True))
        finally:
            mailbox.cleanup()


def console_diagnostics(output):
    """Keep ephemeral browser credentials out of forwarded failure output."""
    return re.sub(
        r"(?im)^(\s*-\s*(?:cookie|set-cookie|authorization|x-csrf-token)\s*:)[^\r\n]*",
        r"\1 [redacted]",
        output,
    )


def run_browser(node, environment, extra=()):
    log_path = WORKSPACE / ".cache" / "playwright-run.log"
    with log_path.open("w", encoding="utf-8") as log:
        result = subprocess.run(
            [
                node,
                str(WORKSPACE / "frontend/node_modules/@playwright/test/cli.js"),
                "test",
                *extra,
            ],
            cwd=WORKSPACE / "frontend",
            env=environment,
            check=False,
            # Full serial suite on slower laptops; individual journey limits
            # and zero retries remain enforced by Playwright.
            timeout=2400,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    # Keep the full UTF-8 artifact, but support Windows consoles whose
    # default encoding cannot print Playwright's Unicode separators.
    output = log_path.read_text(encoding="utf-8", errors="replace")
    print(
        console_diagnostics(output)
        .encode("ascii", errors="backslashreplace")
        .decode("ascii")
    )
    if result.returncode != 0:
        raise RuntimeError("Browser checks failed; see the local test output.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"Browser check failed: {error}", file=sys.stderr)
        sys.exit(1)
