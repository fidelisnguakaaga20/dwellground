"""Prepare the separate live-test database and invited test accounts (F30, decision 166).

  setup        Create dwellground_live_test on this project's own cluster (never replacing
               one), bring it to the current migration, create its application role and
               write ignored .local/live-test/live-test.env with new, separate keys.
  address URL  Record the public HTTPS address, for example the tunnel address.
  check        Say whether the live-test settings would start, listing any problems.
  testers N    Create N more invited tester accounts (tester-NN@example.org). Their
               passwords go to ignored .local/live-test/testers.txt and are never printed.
  reset EMAIL  Give one tester a new password (same file) and sign them out everywhere.
  staff        Invite a staff member: --email, --name, --role. The password and setup
               token go to ignored files under .local/live-test/.
  start        Start the API, web app and workers with these settings on 127.0.0.1
               only (http://127.0.0.1:3000), after running the retention schedule once.
  stop         Stop them.
  status       Say which are running and whether the app answers.
  backup       Take a checked, sealed snapshot of the live-test database, its files and
               settings in ignored .local/live-test/recovery (restored into a fresh
               recovery database and checked before it counts).
  health       Check the running live test: the app answers, background work is not
               stuck or failing, retention keeps up and the newest snapshot is under
               24 hours old (--offsite FOLDER also checks the newest encrypted copy).
               Counts only. Exit 0 all well, 1 attention needed, 2 could not run.
  signup open|closed   Open or close public sign-up (needs real email to open).
  scanner on|off       Turn real photo checking on, only after loopback ClamAV passes an
               ordinary file and refuses the standard test virus, or turn it off.
  sms on SENDER|off    Send real phone codes through Termii with that sender name, using
               the key in .local/live-test/termii-api-key (never printed), or stop.
  areas EMAIL  Open Dawaki and Gwarinpa (FCT) for listing, recorded as the pilot decision
               by that privileged administrator for one year (SRS-A-003, decision 205).

Made-up example.org addresses only: no real personal data. Nothing is exposed; starting
a tunnel is the founder's decision. Prints counts and paths, never secrets.
"""

import argparse
import asyncio
import base64
import json
import os
import re
import secrets
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))
sys.path.insert(0, str(WORKSPACE / "scripts"))

from anyio import to_thread
from app.core.auth_security import PASSWORD_HASHER
from app.core.config import (
    BACKEND_DIRECTORY,
    LIVE_TEST_DATABASE,
    SCHEMA_OWNER,
    Settings,
)
from app.integrations.media_scanner import MediaFailure, scan_bytes
from app.models.auth import STAFF_ROLES, AuthAuditLog, AuthSession, User, UserRole
from app.services.local_staff import assert_owned_live_test_database
from app.services.mfa import provision_staff
from database_roles import ensure_role, grant_sql, scram_verifier
from dev_database import atomic_write_env
from pydantic import SecretStr, ValidationError
from rotate_mfa_key import env_values, with_values
from sqlalchemy import select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

FOLDER = WORKSPACE / ".local/live-test"
ENV = FOLDER / "live-test.env"
TESTERS = FOLDER / "testers.txt"
STAFF = FOLDER / "staff.txt"
INVITES = FOLDER / "staff-invites"
# Off-server copies (decision 195): sealed to the founder's public key, which is the only
# key the server holds; the laptop downloads them with scripts/pull_backups.py.
OFFSITE_KEY = FOLDER / "offsite-public.key"
OFFSITE = FOLDER / "offsite"
OFFSITE_KEEP_DAYS = 7
APP_ROLE = "dwellground_live_app"
TESTER = re.compile(r"tester-(\d{2,4})@example\.org")
FIXED = {
    "DWELLGROUND_ENVIRONMENT": "live_test",
    "DWELLGROUND_AUTH_COOKIE_SECURE": "true",
    "DWELLGROUND_API_DOCS": "false",
    "DWELLGROUND_CLIENT_ADDRESS_HEADER": "cf-connecting-ip",
    # Separate local folders, so live-test files never mix with development ones.
    "DWELLGROUND_LOCAL_MAILBOX": ".local/live-test/mail",
    "DWELLGROUND_LOCAL_SMS_MAILBOX": ".local/live-test/sms",
    "DWELLGROUND_LOCAL_PHOTO_QUARANTINE": ".local/live-test/photo-quarantine",
    "DWELLGROUND_LOCAL_PHOTO_DERIVATIVES": ".local/live-test/photo-derivatives",
    "DWELLGROUND_LOCAL_EVIDENCE_QUARANTINE": ".local/live-test/evidence-quarantine",
    "DWELLGROUND_LOCAL_EVIDENCE_DERIVATIVES": ".local/live-test/evidence-derivatives",
}


def private_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_env(path, content)
    try:
        path.chmod(0o600)
    except OSError:
        pass


def read_env(path=ENV):
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def owner_url(settings=None):
    """The schema owner's URL for the live-test database, from the development settings."""
    settings = settings or Settings()
    if settings.environment != "development" or settings.database_url is None:
        raise RuntimeError("Run this from the project's development settings.")
    url = make_url(settings.database_url.get_secret_value())
    if (url.host, url.port, url.username, url.database) != (
        "127.0.0.1",
        15432,
        SCHEMA_OWNER,
        "dwellground_dev",
    ):
        raise RuntimeError(
            "The development settings do not describe this project's cluster."
        )
    return url


def secret(url):
    return SecretStr(url.render_as_string(hide_password=False))


def env_update(content, app_url, owner):
    """Add what is missing; keep existing keys and passwords so reruns change nothing."""
    values = env_values(content)
    updates = {k: v for k, v in FIXED.items() if values.get(k) != v}
    updates["DWELLGROUND_DATABASE_URL"] = app_url
    updates["DWELLGROUND_MIGRATION_DATABASE_URL"] = owner
    if not values.get("DWELLGROUND_SELF_REGISTRATION"):
        # Closed until the founder opens it with "signup open" (decision 197).
        updates["DWELLGROUND_SELF_REGISTRATION"] = "false"
    if not values.get("DWELLGROUND_MEDIA_SCANNER"):
        # Off until "scanner on" proves ClamAV works (decision 202).
        updates["DWELLGROUND_MEDIA_SCANNER"] = "unconfigured"
    if not values.get("DWELLGROUND_PHONE_OTP_KEY"):
        updates["DWELLGROUND_PHONE_OTP_KEY"] = secrets.token_urlsafe(32)
    if not values.get("DWELLGROUND_MFA_ENCRYPTION_KEY"):
        key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
        updates["DWELLGROUND_MFA_ENCRYPTION_KEY"] = key
    return with_values(content, updates)


def address_update(content, address):
    parts = urlsplit(address)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.hostname in {"localhost", "127.0.0.1", "::1"}
        or parts.username
        or parts.password
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
    ):
        raise ValueError(
            "Give the public HTTPS address only, like https://name.example.org"
        )
    origin = f"https://{parts.netloc}"
    return with_values(
        content,
        {
            "DWELLGROUND_AUTH_ALLOWED_ORIGINS": json.dumps([origin]),
            "DWELLGROUND_AUTH_LINK_ORIGIN": origin,
        },
    )


def live_settings(path=ENV):
    if not path.exists():
        raise RuntimeError("Run setup first.")
    return Settings(_env_file=path)


def problems(path=ENV):
    if not path.exists():
        return ["run setup first"]
    if "DWELLGROUND_AUTH_LINK_ORIGIN" not in env_values(read_env(path)):
        return ["record the public HTTPS address first: address https://<address>"]
    try:
        live_settings(path)
    except ValidationError as error:
        return [item["msg"].removeprefix("Value error, ") for item in error.errors()]
    return []


def signup(state, path=ENV):
    """Open or close public sign-up; opening is refused unless the settings would start."""
    before = read_env(path)
    after = with_values(
        before, {"DWELLGROUND_SELF_REGISTRATION": str(state == "open").lower()}
    )
    private_write(path, after)
    found = problems(path)
    if found:
        private_write(path, before)
        print(f"Sign-up was not changed: {'; '.join(found)}")
        return 1
    print(
        f"Sign-up is {state} in the settings. Rerun server_units.py and restart the API "
        "for it to take effect."
    )
    return 0


# The standard EICAR anti-virus test file, split so this script itself is not flagged.
TEST_VIRUS = (
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
)


def scanner_problem(path=ENV, scan=scan_bytes):
    """None when loopback ClamAV passes an ordinary file and refuses the test virus."""
    port = env_values(read_env(path)).get("DWELLGROUND_MEDIA_CLAMAV_PORT") or "3310"
    probe = SimpleNamespace(
        media_scanner="clamav",
        media_clamav_port=int(port),
        media_scanner_timeout_seconds=20,
    )
    try:
        scan(probe, b"DWELLGROUND scanner check: an ordinary harmless file.\n")
    except MediaFailure as error:
        return f"ClamAV did not pass an ordinary file ({error.code})"
    try:
        scan(probe, TEST_VIRUS)
    except MediaFailure as error:
        return (
            None
            if error.rejected
            else f"ClamAV did not check the test virus ({error.code})"
        )
    return "ClamAV let the standard test virus through"


def scanner(state, path=ENV, scan=scan_bytes):
    """Turn real photo checking on only after ClamAV proves it works, or turn it off."""
    if state == "on":
        problem = scanner_problem(path, scan)
        if problem:
            print(f"Photo checking was not turned on: {problem}.")
            return 1
    before = read_env(path)
    value = "clamav" if state == "on" else "unconfigured"
    private_write(path, with_values(before, {"DWELLGROUND_MEDIA_SCANNER": value}))
    found = problems(path)
    if found:
        private_write(path, before)
        print(f"Photo checking was not changed: {'; '.join(found)}")
        return 1
    print(
        f"Photo checking is {state} in the settings. Rerun server_units.py and restart the "
        "API and photo worker for it to take effect."
    )
    return 0


TERMII_KEY = FOLDER / "termii-api-key"


def sms(state, sender=None, path=ENV, key_file=TERMII_KEY):
    """Turn real phone codes through Termii on with the assigned sender name, or off.

    The key is read from the private file the founder wrote and is never printed.
    """
    before = read_env(path)
    if state == "on":
        key = key_file.read_text(encoding="utf-8").strip() if key_file.exists() else ""
        if not re.fullmatch(r"[A-Za-z0-9_.\-]{20,300}", key):
            print(f"Real texts were not turned on: no usable key in {key_file.name}.")
            return 1
        half = len(key) // 2
        if len(key) % 2 == 0 and key[:half] == key[half:]:
            # 28 December 2026: a key pasted twice looked right at both ends but Termii refused it.
            print(
                f"Real texts were not turned on: the key in {key_file.name} was pasted twice."
            )
            return 1
        if not sender or not re.fullmatch(r"[A-Za-z0-9 -]{3,11}", sender):
            print("Real texts were not turned on: give the 3-11 character sender name.")
            return 1
        values = {
            "DWELLGROUND_TERMII_API_KEY": key,
            "DWELLGROUND_TERMII_SENDER": sender,
        }
    else:
        values = {"DWELLGROUND_TERMII_API_KEY": None, "DWELLGROUND_TERMII_SENDER": None}
    private_write(path, with_values(before, values))
    found = problems(path)
    if found:
        private_write(path, before)
        print(f"Real texts were not changed: {'; '.join(found)}")
        return 1
    print(
        f"Real phone codes are {state} in the settings. Rerun server_units.py and restart "
        "the API for it to take effect."
    )
    return 0


GOOGLE_SECRET = FOLDER / "google-client-secret"
GOOGLE_CLIENT = re.compile(r"[0-9]{6,30}-[a-z0-9]{10,64}\.apps\.googleusercontent\.com")


def google(state, client_id=None, path=ENV, secret_file=GOOGLE_SECRET):
    """Turn Google sign-in on with the founder's client, or off (SRS-A-002, decision 227).

    The client secret is read from the private file the founder wrote and is never printed.
    """
    before = read_env(path)
    if state == "on":
        secret = (
            secret_file.read_text(encoding="utf-8").strip()
            if secret_file.exists()
            else ""
        )
        if not re.fullmatch(r"[A-Za-z0-9_\-]{20,100}", secret):
            print(
                f"Google sign-in was not turned on: no usable secret in {secret_file.name}."
            )
            return 1
        if not client_id or not GOOGLE_CLIENT.fullmatch(client_id):
            print(
                "Google sign-in was not turned on: give the client ID ending in "
                ".apps.googleusercontent.com."
            )
            return 1
        values = {
            "DWELLGROUND_GOOGLE_CLIENT_ID": client_id,
            "DWELLGROUND_GOOGLE_CLIENT_SECRET": secret,
        }
    else:
        values = {
            "DWELLGROUND_GOOGLE_CLIENT_ID": None,
            "DWELLGROUND_GOOGLE_CLIENT_SECRET": None,
        }
    private_write(path, with_values(before, values))
    found = problems(path)
    if found:
        private_write(path, before)
        print(f"Google sign-in was not changed: {'; '.join(found)}")
        return 1
    print(
        f"Google sign-in is {state} in the settings. Rerun server_units.py and restart "
        "the API for it to take effect."
    )
    return 0


def stored_app_password(content):
    stored = env_values(content).get("DWELLGROUND_DATABASE_URL")
    if not stored:
        return None
    try:
        url = make_url(stored)
    except Exception:  # noqa: BLE001 - the parse error would quote the password
        raise RuntimeError(
            "The stored live-test database setting is unexpected; nothing changed."
        ) from None
    if (url.host, url.port, url.database, url.username) != (
        "127.0.0.1",
        15432,
        LIVE_TEST_DATABASE,
        APP_ROLE,
    ) or not url.password:
        raise RuntimeError(
            "The stored live-test database setting is unexpected; nothing changed."
        )
    return url.password


async def project_cluster_check(connection):
    actual = await connection.scalar(text("SHOW data_directory"))
    expected = BACKEND_DIRECTORY.parent / ".local/postgres/data"
    if Path(actual).resolve() != expected.resolve():
        raise RuntimeError("Refusing: not this project's own database cluster.")


async def create_database(owner):
    engine = create_async_engine(
        secret(owner.set(database="postgres")).get_secret_value(),
        poolclass=NullPool,
        isolation_level="AUTOCOMMIT",
    )
    try:
        async with engine.connect() as connection:
            await project_cluster_check(connection)
            exists = await connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": LIVE_TEST_DATABASE},
            )
            if not exists:
                await connection.exec_driver_sql(
                    f"CREATE DATABASE {LIVE_TEST_DATABASE} OWNER {SCHEMA_OWNER}"
                )
            return not exists
    finally:
        await engine.dispose()


def migrate(owner):
    value = secret(owner).get_secret_value()
    environment = os.environ.copy()
    environment.update(
        {
            "DWELLGROUND_ENVIRONMENT": "development",
            "DWELLGROUND_DATABASE_URL": value,
            "DWELLGROUND_MIGRATION_DATABASE_URL": value,
        }
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(BACKEND_DIRECTORY / "alembic.ini"),
            "upgrade",
            "head",
        ],
        check=False,
        cwd=BACKEND_DIRECTORY,
        env=environment,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0:
        # Never show the output: a driver error can quote the connection password.
        raise RuntimeError("The live-test migration failed; nothing else changed.")


async def setup():
    owner = owner_url().set(database=LIVE_TEST_DATABASE)
    created = await create_database(owner)
    await asyncio.to_thread(migrate, owner)
    content = read_env()
    password = stored_app_password(content)
    fresh = password is None
    password = password or secrets.token_urlsafe(32)
    engine = create_async_engine(secret(owner).get_secret_value(), poolclass=NullPool)
    try:
        await assert_owned_live_test_database(secret(owner), engine)
        async with engine.begin() as connection:
            verifier = scram_verifier(password) if fresh else None
            await ensure_role(connection, APP_ROLE, verifier)
            for statement in grant_sql(LIVE_TEST_DATABASE, SCHEMA_OWNER, APP_ROLE):
                await connection.execute(text(statement))
    finally:
        await engine.dispose()
    app_url = owner.set(username=APP_ROLE, password=password)
    private_write(
        ENV,
        env_update(
            content,
            app_url.render_as_string(hide_password=False),
            owner.render_as_string(hide_password=False),
        ),
    )
    await check_app_role(secret(app_url))
    return created


async def check_app_role(app_secret):
    engine = create_async_engine(app_secret.get_secret_value(), poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            if await connection.scalar(text("SELECT current_user")) != APP_ROLE:
                raise RuntimeError(
                    "The application role check connected as another role."
                )
            await connection.scalar(text("SELECT count(*) FROM alembic_version"))
            if await connection.scalar(
                text("SELECT has_schema_privilege(current_user, 'public', 'CREATE')")
            ):
                raise RuntimeError(
                    "The live-test application role can change the schema."
                )
    finally:
        await engine.dispose()


def new_password():
    return secrets.token_urlsafe(18)


def saved(path):
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return dict(line.split("\t", 1) for line in lines if "\t" in line)


def save(path, entries, header):
    body = "".join(
        f"{email}\t{password}\n" for email, password in sorted(entries.items())
    )
    private_write(path, f"# {header}\n" + body)


async def create_testers(database, count):
    """Create `count` verified ordinary accounts after the highest existing tester number."""
    emails = (
        await database.execute(
            select(User.email).where(User.email.like("tester-%@example.org"))
        )
    ).scalars()
    numbers = [int(m.group(1)) for e in emails if (m := TESTER.fullmatch(e))]
    start = max(numbers, default=0) + 1
    if start + count - 1 > 9999:
        raise ValueError("Too many tester accounts.")
    created, now = {}, datetime.now(UTC)
    for number in range(start, start + count):
        email = f"tester-{number:02d}@example.org"
        password = new_password()
        encoded = await to_thread.run_sync(PASSWORD_HASHER.hash, password)
        user = User(
            full_name=f"Tester {number:02d}",
            email=email,
            password_hash=encoded,
            email_verified_at=now,
        )
        database.add(user)
        await database.flush()
        database.add(UserRole(user_id=user.id, role="tenant"))
        database.add(AuthAuditLog(user_id=user.id, action="registered", created_at=now))
        created[email] = password
    return created


async def reset_tester(database, email):
    if not TESTER.fullmatch(email):
        raise ValueError(
            "Only invited tester accounts (tester-NN@example.org) can be reset here."
        )
    user = await database.scalar(
        select(User).where(User.email == email).with_for_update()
    )
    if user is None:
        raise ValueError("No such tester account.")
    password, now = new_password(), datetime.now(UTC)
    user.password_hash = await to_thread.run_sync(PASSWORD_HASHER.hash, password)
    await database.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    database.add(AuthAuditLog(user_id=user.id, action="password_reset", created_at=now))
    return password


OPEN_AREAS = ("Dawaki", "Gwarinpa")
PLACES = uuid.UUID("5d1f0c2e-9a4b-4c1e-8f3a-6b2d7e9c0a14")


def place(kind, label, parent=None):
    """The same id on every run, so opening areas twice adds nothing twice."""
    from app.schemas.geography import NodeCreate

    identity = uuid.uuid5(PLACES, f"{kind}:{label}")
    return NodeCreate(request_id=identity, parent_id=parent, kind=kind, label=label)


async def open_areas(database, email):
    """Record Dawaki and Gwarinpa as open for listing, as the named administrator."""
    from app.models.pilot import PilotHead
    from app.schemas.pilot import PilotSave
    from app.services import pilot
    from app.services.geography import create_node

    actor = await database.scalar(
        select(User).where(User.email == email.strip().lower())
    )
    roles = (
        set(
            await database.scalars(
                select(UserRole.role).where(UserRole.user_id == actor.id)
            )
        )
        if actor
        else set()
    )
    if (
        actor is None
        or actor.status != "active"
        or roles != {"privileged_administrator"}
    ):
        raise ValueError(
            "Give the email of an active, sole-role privileged administrator."
        )
    moment = datetime.now(UTC)
    country = await create_node(database, actor, place("country", "Nigeria"), moment)
    region = await create_node(
        database,
        actor,
        place("region", "Federal Capital Territory", country.id),
        moment,
    )
    areas = [
        (
            await create_node(
                database, actor, place("neighborhood", label, region.id), moment
            )
        ).id
        for label in OPEN_AREAS
    ]
    head = await database.get(PilotHead, 1)
    decision = PilotSave(
        expected_version=head.version if head else 0,
        state="approved",
        region_id=region.id,
        neighborhood_ids=areas,
        include_localities=True,
        property_types=["self_contained", "flat", "house"],
        information_categories=[
            "road_access",
            "transport",
            "amenities",
            "water",
            "electricity",
            "drainage",
            "commuting",
        ],
        coverage_reference="SRS-A-003-DAWAKI-GWARINPA",
        verification_reference="SRS-A-003-OWNER-LISTING",
        responsibility_reference="FOUNDER-ADMINISTRATOR",
        privacy_reference="PRIVACY-NOTICE",
        fct_confirmed=True,
        operating_decision_confirmed=True,
        valid_from=moment,
        valid_until=moment + timedelta(days=365),
    )
    saved_decision = await pilot.save(database, actor, decision)
    return saved_decision.version


async def with_database(step, path=ENV):
    """Account steps connect as the schema owner and need only setup, not the address."""
    stored = env_values(read_env(path)).get("DWELLGROUND_MIGRATION_DATABASE_URL")
    if not stored:
        raise RuntimeError("Run setup first.")
    owner = SecretStr(stored)
    engine = create_async_engine(owner.get_secret_value(), poolclass=NullPool)
    try:
        await assert_owned_live_test_database(owner, engine)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as database, database.begin():
            return await step(database)
    finally:
        await engine.dispose()


def backup():
    """Run the recovery tool on the live-test database; print only its summary."""
    result = subprocess.run(
        [
            sys.executable,
            str(WORKSPACE / "scripts/recovery_audit.py"),
            "--live-test",
            "--backup-restore",
        ],
        cwd=WORKSPACE,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=3 * 60 * 60,
    )
    if result.returncode != 0:
        # The recovery tool prints only a short, credential-free reason.
        reason = (result.stderr.strip().splitlines() or ["no reason given"])[-1]
        raise RuntimeError(f"The live-test backup did not complete: {reason}")
    report = json.loads(result.stdout)
    drill = report["backup_restore"]
    print(
        f"Live-test snapshot {report['snapshot_id']} sealed in ignored "
        ".local/live-test/recovery/."
    )
    print(
        f"It was restored into a fresh recovery database and checked: "
        f"{drill['restored_tables']} tables, {drill['restored_rows']} rows, "
        f"{drill['restored_media_files']} files."
    )
    return seal_offsite(report["snapshot_id"])


def seal_offsite(snapshot_id):
    """Encrypt the new snapshot for the laptop's download and drop copies past a week."""
    if not OFFSITE_KEY.is_file():
        print("No off-server backup key on this machine yet; no encrypted copy made.")
        return 0
    OFFSITE.mkdir(mode=0o700, exist_ok=True)
    tool = str(WORKSPACE / "scripts/offsite_backup.py")
    steps = (
        [
            "seal",
            "--snapshot",
            str(FOLDER / "recovery" / snapshot_id),
            "--public-key",
            str(OFFSITE_KEY),
            "--destination",
            str(OFFSITE),
        ],
        [
            "prune",
            "--destination",
            str(OFFSITE),
            "--keep-days",
            str(OFFSITE_KEEP_DAYS),
            "--apply",
        ],
    )
    for step in steps:
        result = subprocess.run(
            [sys.executable, tool, *step],
            cwd=WORKSPACE,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60 * 60,
        )
        # The tool prints names, sizes and digests only.
        print(result.stdout.strip())
        if result.returncode != 0:
            raise RuntimeError(f"The encrypted off-server copy failed at {step[0]}.")
    return 0


def health(offsite=None):
    """The operations check on the live test, including the API through loopback."""
    import live_servers

    command = [
        sys.executable,
        str(WORKSPACE / "scripts/ops_check.py"),
        "--live-test",
        "--api",
        f"http://{live_servers.HOST}:{live_servers.API_PORT}",
    ]
    if offsite:
        command += ["--offsite", offsite]
    # ops_check prints counts only; its exit code is the result.
    return subprocess.run(
        command, cwd=WORKSPACE, check=False, timeout=10 * 60
    ).returncode


def servers(command):
    import live_servers

    if command == "start":
        live_servers.start(private_write, read_env, problems)
        print(f"The live test is running on this computer only: {live_servers.WEB}")
        print("Nothing is reachable from outside until a tunnel is started.")
        print("Logs are in ignored .local/live-test/logs/. Stop it with: stop")
        return 0
    if command == "stop":
        stopped = live_servers.stop()
        print("Stopped: " + (", ".join(stopped) if stopped else "nothing was running."))
        return 0
    state = live_servers.status()
    if not state["running"]:
        print("The live test is not running.")
        return 1
    print("Running: " + ", ".join(state["running"]))
    if state["stopped"]:
        print("Not running: " + ", ".join(state["stopped"]))
    print("The app answers." if state["ready"] else "The app does not answer yet.")
    return 0 if state["ready"] and not state["stopped"] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup")
    commands.add_parser("check")
    for name in ("start", "stop", "status", "backup"):
        commands.add_parser(name)
    commands.add_parser("health").add_argument("--offsite", metavar="FOLDER")
    commands.add_parser("address").add_argument("url")
    commands.add_parser("signup").add_argument("state", choices=("open", "closed"))
    commands.add_parser("scanner").add_argument("state", choices=("on", "off"))
    texts = commands.add_parser("sms")
    texts.add_argument("state", choices=("on", "off"))
    texts.add_argument("sender", nargs="?")
    sign_in = commands.add_parser("google")
    sign_in.add_argument("state", choices=("on", "off"))
    sign_in.add_argument("client_id", nargs="?")
    commands.add_parser("areas").add_argument("email")
    commands.add_parser("testers").add_argument("count", type=int)
    commands.add_parser("reset").add_argument("email")
    staff = commands.add_parser("staff")
    staff.add_argument("--email", required=True)
    staff.add_argument("--name", required=True)
    staff.add_argument(
        "--role", required=True, choices=sorted(STAFF_ROLES - {"research_analyst"})
    )
    arguments = parser.parse_args(argv)
    shown = FOLDER.relative_to(WORKSPACE).as_posix()

    if arguments.command == "setup":
        created = asyncio.run(setup())
        state = "created" if created else "already existed and was kept"
        print(
            f"The live-test database {state}; it is at the current migration with its own"
        )
        print(f"application role. Settings are in ignored {shown}/live-test.env.")
        print("Next: address https://<public address>, then check.")
        return 0
    if arguments.command == "address":
        private_write(ENV, address_update(read_env(), arguments.url))
        print("Public address recorded. Run check.")
        return 0
    if arguments.command == "signup":
        return signup(arguments.state)
    if arguments.command == "scanner":
        return scanner(arguments.state)
    if arguments.command == "sms":
        return sms(arguments.state, arguments.sender)
    if arguments.command == "google":
        return google(arguments.state, arguments.client_id)
    if arguments.command == "areas":
        version = asyncio.run(
            with_database(lambda database: open_areas(database, arguments.email))
        )
        print(
            f"Dawaki and Gwarinpa are open for listing until this time next year "
            f"(pilot decision {version})."
        )
        return 0
    if arguments.command == "check":
        found = problems()
        if found:
            print("The live-test settings would not start:")
            for item in found:
                print(f"  - {item}")
            return 1
        print(
            "The live-test settings would start. Nothing is exposed until a tunnel runs."
        )
        return 0
    if arguments.command in {"start", "stop", "status"}:
        return servers(arguments.command)
    if arguments.command == "backup":
        return backup()
    if arguments.command == "health":
        return health(arguments.offsite)
    if arguments.command == "testers":
        if not 1 <= arguments.count <= 50:
            raise ValueError("Create between 1 and 50 testers at a time.")
        created = asyncio.run(
            with_database(lambda database: create_testers(database, arguments.count))
        )
        save(
            TESTERS,
            {**saved(TESTERS), **created},
            "Invited live-test testers: email, password",
        )
        print(
            f"Created {len(created)} tester accounts. Logins are in ignored {shown}/testers.txt."
        )
        return 0
    if arguments.command == "reset":
        password = asyncio.run(
            with_database(lambda database: reset_tester(database, arguments.email))
        )
        save(
            TESTERS,
            {**saved(TESTERS), arguments.email: password},
            "Invited live-test testers: email, password",
        )
        print(
            f"New password saved in ignored {shown}/testers.txt; their sessions were ended."
        )
        return 0
    password = new_password()

    async def invite(database):
        return await provision_staff(
            database,
            email=arguments.email,
            full_name=arguments.name,
            password=password,
            role=arguments.role,
        )

    token = asyncio.run(with_database(invite))
    save(
        STAFF,
        {**saved(STAFF), arguments.email: password},
        "Live-test staff: email, password",
    )
    private_write(
        INVITES / f"{arguments.email}.json",
        json.dumps(
            {"email": arguments.email, "role": arguments.role, "setup_token": token}
        )
        + "\n",
    )
    print(
        f"Staff invited. Password in {shown}/staff.txt and setup token in {shown}/staff-invites/."
    )
    print("They open /staff-setup on the live-test address within 24 hours.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, SQLAlchemyError) as error:
        name = type(error).__name__
        detail = "" if isinstance(error, SQLAlchemyError) else f": {error}"
        print(f"Live-test step stopped ({name}){detail}", file=sys.stderr)
        raise SystemExit(1) from None
