"""Founder rehearsal: the website and API in test mode on the load-test made-up data.

``start`` keeps the website (127.0.0.1:3000), the API (127.0.0.1:8100) and a photo
worker running until Ctrl+C, using only the guarded auth test database that
``load_test.py seed`` filled with made-up published listings, owners and tenants. It
adds one rehearsal staff login per staff role and writes every login to the ignored
``.local/rehearsal/logins.txt``; nothing secret is printed. Like the load-test server it
uses the backend tests' stand-in for positive findings, so it is test mode only and
never touches the development or live-test databases (decision 178).
"""

import argparse
import asyncio
import json
import os
import secrets
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path

import live_servers
import load_test
from keep_awake import keep_awake

ROOT = load_test.ROOT
FOLDER = ROOT / ".local" / "rehearsal"
LOGINS = FOLDER / "logins.txt"
STAFF = FOLDER / "staff.json"
LOGS = ROOT / ".cache" / "rehearsal"
PROCESSES = LOGS / "processes.json"
# What each recorded process's command line must contain before stop ends it.
MARKERS = {
    "api": ("rehearsal.py", "start"),
    "web": ("next", "start"),
    "media": ("media_worker.py",),
}
HOST, API_PORT, WEB_PORT = "127.0.0.1", 8100, 3000
ORIGIN = f"http://{HOST}:{WEB_PORT}"
ROLES = (
    ("privileged", "privileged_administrator"),
    ("admin", "administrator"),
    ("verifier", "property_verifier"),
    ("reporter", "field_reporter"),
)


def write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.chmod(0o600)
    os.replace(temporary, path)


def read_staff() -> dict:
    return json.loads(STAFF.read_text(encoding="utf-8")) if STAFF.exists() else {}


async def prepare(state, new_staff: bool) -> dict:
    """Check the made-up data is still there and give each staff role a login."""
    from app.models.auth import User
    from app.services.mfa import provision_staff
    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from tests.auth.support import assert_owned_auth_database

    env = load_test.environment(state)
    try:
        await assert_owned_auth_database(env.engine, env.database_url)
        factory = async_sessionmaker(env.engine, expire_on_commit=False)
        async with factory() as database:
            tenants = await database.scalar(
                select(func.count())
                .select_from(User)
                .where(User.email.in_(state.get("tenants") or [""]))
            )
        if not tenants:
            raise SystemExit(
                "The made-up data is gone (a test run clears it). "
                "Run load_test.py seed again, then start."
            )
        staff = {} if new_staff else read_staff()
        for key, role in ROLES:
            login = staff.get(key)
            async with factory() as database:
                found = login and await database.scalar(
                    select(User.id).where(User.email == login["email"])
                )
            if found:
                continue
            email = f"rehearsal-{key}-{secrets.token_hex(3)}@example.com"
            password = secrets.token_urlsafe(18)
            async with factory() as database, database.begin():
                token = await provision_staff(
                    database,
                    email=email,
                    full_name=f"Rehearsal {key.title()}",
                    password=password,
                    role=role,
                )
            staff[key] = {
                "email": email,
                "password": password,
                "role": role,
                "token": token,
            }
        write_private(STAFF, json.dumps(staff, indent=1))
        return staff
    finally:
        await env.engine.dispose()


def logins_text(state, staff) -> str:
    owners = sorted(
        {
            f"load-owner-{number - number % load_test.LISTINGS_PER_OWNER}@example.com"
            for number in range(len(state["listings"]))
        },
        key=lambda email: int(email.split("-")[2].split("@")[0]),
    )
    lines = [
        "DWELLGROUND rehearsal logins (made-up accounts, test mode only).",
        "Keep this file private. Open http://127.0.0.1:3000 while rehearsal.py start runs.",
        "",
        f"Tenants and owners all use the password: {state['tenant_password']}",
        f"Tenants: {', '.join(state['tenants'][:5])} (and {len(state['tenants'])} in all)",
        f"Owners: {', '.join(owners[:5])} (and {len(owners)} in all)",
        "",
        "Staff: first open http://127.0.0.1:3000/staff-setup and enter the email,",
        "password and activation token below. Add the setup key it shows to an",
        "authenticator app on your phone, type its 6-digit code, and save the backup",
        "codes. Activation tokens last 24 hours; run start --new-staff for fresh ones.",
        "",
    ]
    for key, _ in ROLES:
        login = staff[key]
        lines += [
            f"{login['role']}:",
            f"  email: {login['email']}",
            f"  password: {login['password']}",
            f"  activation token: {login['token']}",
            "",
        ]
    return "\n".join(lines)


@contextmanager
def web_server():
    import shutil

    node = shutil.which("node")
    if node is None:
        raise SystemExit("Node.js is required for the website.")
    try:
        # The built web app's API address is fixed at build time (decision 168).
        live_servers.check_built_web()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    environment = {**os.environ, "NEXT_TELEMETRY_DISABLED": "1"}
    with (LOGS / "web.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                node,
                str(ROOT / "frontend/node_modules/next/dist/bin/next"),
                "start",
                "--hostname",
                HOST,
                "--port",
                str(WEB_PORT),
                "--keepAliveTimeout",
                "120000",
            ],
            cwd=ROOT / "frontend",
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            yield process
        finally:
            stop(process)


@contextmanager
def photo_worker(env, scanner_port):
    """The guarded media worker, so photos a new owner adds become ready."""
    overrides = {
        "DWELLGROUND_ENVIRONMENT": "test",
        "DWELLGROUND_DATABASE_URL": env.database_url.get_secret_value(),
        "DWELLGROUND_LOCAL_PHOTO_QUARANTINE": str(env.mailbox / "photos"),
        "DWELLGROUND_LOCAL_PHOTO_DERIVATIVES": str(env.mailbox / "derivatives"),
        "DWELLGROUND_MEDIA_SCANNER": "clamav",
        "DWELLGROUND_MEDIA_CLAMAV_PORT": str(scanner_port),
    }
    with (LOGS / "media-worker.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                str(ROOT / "scripts/media_worker.py"),
                "--test-database",
                "--poll-seconds",
                "2",
            ],
            cwd=ROOT,
            env={**os.environ, **overrides},
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            yield process
        finally:
            stop(process)


def stop(process) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def start(new_staff: bool) -> None:
    import uvicorn
    from app.main import create_app
    from tests.media_scanner_fixture import synthetic_scanner

    state = load_test.read_state()
    for port in (API_PORT, WEB_PORT):
        if not load_test.port_free(port):
            raise SystemExit(
                f"Port {port} is in use. Stop the development preview first; "
                "nothing was started."
            )
    staff = asyncio.run(prepare(state, new_staff))
    write_private(LOGINS, logins_text(state, staff))
    LOGS.mkdir(parents=True, exist_ok=True)
    env = load_test.environment(state)
    load_test.stand_in()
    with ExitStack() as stack:
        scanner_port, _ = stack.enter_context(synthetic_scanner())
        worker = stack.enter_context(photo_worker(env, scanner_port))
        web = stack.enter_context(web_server())
        # So stop can end them if this window is closed without Ctrl+C.
        write_private(
            PROCESSES,
            json.dumps({"api": os.getpid(), "web": web.pid, "media": worker.pid}),
        )
        stack.callback(PROCESSES.unlink, missing_ok=True)
        settings = env.settings(
            **load_test.client_options(scanner_port),
            auth_allowed_origins=[ORIGIN],
            auth_link_origin=ORIGIN,
            auth_cookie_secure=False,
            # The application's default; the test profile turns background re-checks off.
            public_index_refresh_seconds=2,
        )
        print(f"Rehearsal running: open {ORIGIN}", flush=True)
        print(
            f"Logins are in {LOGINS.relative_to(ROOT)}. Press Ctrl+C to stop.",
            flush=True,
        )
        uvicorn.run(
            create_app(settings),
            host=HOST,
            port=API_PORT,
            log_level="warning",
            timeout_keep_alive=75,
        )
    print("Rehearsal stopped.")


def ours(pid: int, kind: str) -> bool:
    """True only while the process is still one this tool started."""
    line = live_servers.command_line(pid).lower()
    if not line or not all(marker in line for marker in MARKERS[kind]):
        return False
    # The API is this script itself, possibly started with a relative path.
    return kind == "api" or str(ROOT).lower() in line


def stop_leftovers() -> None:
    """End rehearsal processes left behind when the window closed without Ctrl+C."""
    if not PROCESSES.exists():
        print("Nothing to stop.")
        return
    recorded = json.loads(PROCESSES.read_text(encoding="utf-8"))
    ended = 0
    for kind, pid in recorded.items():
        if kind in MARKERS and ours(int(pid), kind):
            live_servers.end(int(pid))
            ended += 1
    PROCESSES.unlink(missing_ok=True)
    print(f"Stopped {ended} rehearsal process(es).")


def mail(recipient: str | None, open_link: bool) -> None:
    """The newest local test messages; a link opens in the browser, never printed."""
    import webbrowser

    from app.services.local_mail import synthetic_recipient

    if (
        recipient
        and not synthetic_recipient(recipient)
        and not recipient.startswith("+")
    ):
        raise SystemExit("Only made-up addresses and test phone numbers are kept here.")
    folder = load_test.MEDIA
    found = []
    for path in [*folder.glob("*.json"), *(folder / "sms").glob("*.json")]:
        try:
            message = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if recipient is None or message.get("recipient") == recipient:
            found.append(message)
    found.sort(key=lambda message: message.get("created_at", ""), reverse=True)
    if not found:
        print("No messages yet.")
        return
    for message in found[:5]:
        code = f" code {message['code']}" if message.get("code") else ""
        link = " (has a link)" if message.get("link") else ""
        print(
            f"{message['created_at'][:19]} {message['recipient']} {message['purpose']}{code}{link}"
        )
    newest = found[0]
    if open_link:
        link = newest.get("link")
        if not link or not link.startswith(ORIGIN + "/"):
            raise SystemExit("The newest message has no rehearsal link to open.")
        webbrowser.open(link)
        print("Opened the newest message's link in your browser.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    starting = commands.add_parser("start")
    starting.add_argument(
        "--new-staff",
        action="store_true",
        help="new staff logins and activation tokens",
    )
    commands.add_parser("stop", help="end processes left after a closed window")
    reading = commands.add_parser(
        "mail", help="newest local test emails and phone codes"
    )
    reading.add_argument(
        "recipient", nargs="?", help="a made-up email or test phone number"
    )
    reading.add_argument("--open", action="store_true", help="open the newest link")
    arguments = parser.parse_args()
    return load_test.short_failure(lambda: run(arguments))


def run(arguments) -> int:
    load_test.load_backend()
    if arguments.command == "mail":
        mail(arguments.recipient, arguments.open)
        return 0
    if arguments.command == "stop":
        stop_leftovers()
        return 0
    with keep_awake():
        start(arguments.new_staff)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
