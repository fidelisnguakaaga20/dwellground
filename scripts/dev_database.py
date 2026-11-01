"""Manage only DWELLGROUND's workspace-local PostgreSQL development cluster.

Uses installed PostgreSQL binaries, not an existing service or Docker daemon.
No cluster or database is deleted. Credentials are generated in ignored backend/.env.
"""

import argparse
import os
import secrets
import shutil
import socket
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import unquote, urlparse

WORKSPACE = Path(__file__).resolve().parents[1]
LOCAL = WORKSPACE / ".local" / "postgres"
DATA = LOCAL / "data"
ENV_FILE = WORKSPACE / "backend" / ".env"
PORT = 15432
ROLE = "dwellground"
DATABASES = ("dwellground_dev", "dwellground_test", "dwellground_auth_test")
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def binaries_directory(provided: str | None) -> Path:
    if provided:
        directory = Path(provided).resolve()
    elif found := shutil.which("pg_ctl"):
        directory = Path(found).resolve().parent
    elif os.name == "nt":
        directory = (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "PostgreSQL/18/bin"
        )
    else:
        raise RuntimeError("Install PostgreSQL binaries or provide --pg-bin.")
    if not (directory / executable_name("pg_ctl")).is_file():
        raise RuntimeError(
            "PostgreSQL binaries not found. Provide --pg-bin with their directory."
        )
    return directory


def executable_name(name: str) -> str:
    return f"{name}.exe" if os.name == "nt" else name


def run(directory: Path, name: str, *arguments: str, environment=None, check=True):
    configured_environment = (
        environment if environment is not None else os.environ.copy()
    )
    # Detached servers must not inherit a captured pipe that keeps communicate()
    # waiting on Windows after pg_ctl itself has exited.
    detached_start = name == "pg_ctl" and "start" in arguments
    output_options = (
        {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if detached_start
        else {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    )
    result = subprocess.run(
        [str(directory / executable_name(name)), *arguments],
        env=configured_environment,
        **output_options,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=NO_WINDOW,
        check=False,
        timeout=120,
    )
    if check and result.returncode:
        output = (result.stdout or "") + (result.stderr or "")
        if configured_environment.get("PGPASSWORD"):
            output = output.replace(configured_environment["PGPASSWORD"], "[redacted]")
        detail = output.strip() or "See .local/postgres/server.log for startup details."
        raise RuntimeError(f"{name} failed: {detail}")
    return result


def local_credentials() -> str:
    values = {}
    existing = ENV_FILE.read_text(encoding="utf-8-sig") if ENV_FILE.exists() else ""
    for line in existing.splitlines():
        if line and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    key = "DWELLGROUND_DATABASE_URL"
    if key in values:
        url = urlparse(values[key])
        if (
            url.scheme != "postgresql+asyncpg"
            or url.hostname != "127.0.0.1"
            or url.port != PORT
            or url.username != ROLE
            or url.path != "/dwellground_dev"
            or not url.password
        ):
            raise RuntimeError(
                "Existing backend/.env does not describe this local cluster. No changes made."
            )
        password = unquote(url.password)
    else:
        if (DATA / "PG_VERSION").exists():
            raise RuntimeError(
                "Local cluster exists but its credentials are missing. No changes made."
            )
        password = secrets.token_urlsafe(32)

    additions = []
    for database, variable in zip(
        DATABASES,
        (
            "DWELLGROUND_DATABASE_URL",
            "DWELLGROUND_TEST_DATABASE_URL",
            "DWELLGROUND_AUTH_TEST_DATABASE_URL",
        ),
        strict=True,
    ):
        expected = f"postgresql+asyncpg://{ROLE}:{password}@127.0.0.1:{PORT}/{database}"
        if variable in values and values[variable] != expected:
            raise RuntimeError(
                "Existing database settings disagree. No credentials were overwritten."
            )
        if variable not in values:
            additions.append(f"{variable}={expected}")
    # Preserve the project-owned OTP pepper across restarts; never print it or
    # put it in an example file. Rotating it makes pending test codes unusable.
    if "DWELLGROUND_PHONE_OTP_KEY" not in values:
        additions.append(f"DWELLGROUND_PHONE_OTP_KEY={secrets.token_urlsafe(32)}")
    if "DWELLGROUND_MFA_ENCRYPTION_KEY" not in values:
        import base64

        additions.append(
            "DWELLGROUND_MFA_ENCRYPTION_KEY="
            + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
        )
    if additions:
        ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        prefix = existing + ("\n" if existing and not existing.endswith("\n") else "")
        atomic_write_env(ENV_FILE, prefix + "\n".join(additions) + "\n")
    return password


def atomic_write_env(destination: Path, content: str) -> None:
    """Never truncate working credentials during a failed write/interruption."""
    temporary = destination.with_name(f".env.{uuid.uuid4().hex}.tmp")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def running(directory: Path) -> bool:
    if not (DATA / "PG_VERSION").exists():
        return False
    return (
        run(directory, "pg_ctl", "-D", str(DATA), "status", check=False).returncode == 0
    )


def start(directory: Path) -> None:
    if not LOCAL.resolve().is_relative_to(WORKSPACE):
        raise RuntimeError(
            "The local database directory must stay inside this workspace."
        )
    if not running(directory):
        with socket.socket() as connection:
            if connection.connect_ex(("127.0.0.1", PORT)) == 0:
                raise RuntimeError(
                    f"Port {PORT} is already in use. No existing service was touched."
                )
    password = local_credentials()
    LOCAL.mkdir(parents=True, exist_ok=True)
    if not (DATA / "PG_VERSION").exists():
        if DATA.exists() and any(DATA.iterdir()):
            raise RuntimeError(
                "Incomplete local cluster found. Inspect it manually; no data was deleted."
            )
        password_file = LOCAL / "init-password.txt"
        with password_file.open("x", encoding="utf-8") as handle:
            handle.write(password + "\n")
        password_file.chmod(0o600)
        try:
            run(
                directory,
                "initdb",
                "-D",
                str(DATA),
                "-U",
                ROLE,
                "--encoding=UTF8",
                "--locale=C",
                "--auth-host=scram-sha-256",
                "--auth-local=scram-sha-256",
                "--pwfile",
                str(password_file),
            )
        finally:
            password_file.unlink(missing_ok=True)
    if not running(directory):
        run(
            directory,
            "pg_ctl",
            "-D",
            str(DATA),
            "-l",
            str(LOCAL / "server.log"),
            "-o",
            f"-h 127.0.0.1 -p {PORT}",
            "-w",
            "start",
        )
    environment = os.environ.copy()
    environment["PGPASSWORD"] = password
    environment["PGCONNECT_TIMEOUT"] = "5"
    common = ("-h", "127.0.0.1", "-p", str(PORT), "-U", ROLE)
    for database in DATABASES:
        result = run(
            directory,
            "psql",
            *common,
            "-X",
            "--no-password",
            "-d",
            "postgres",
            "-At",
            "-c",
            f"SELECT 1 FROM pg_database WHERE datname = '{database}'",
            environment=environment,
        )
        if result.stdout.strip() != "1":
            run(
                directory,
                "createdb",
                *common,
                "--no-password",
                database,
                environment=environment,
            )
    print(f"DWELLGROUND PostgreSQL is ready on 127.0.0.1:{PORT}.")
    print(
        "Development/test credentials are in ignored backend/.env; existing services were not used."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "stop", "status"))
    parser.add_argument(
        "--pg-bin", help="Directory containing installed PostgreSQL binaries"
    )
    arguments = parser.parse_args()
    directory = binaries_directory(arguments.pg_bin)
    if arguments.action == "start":
        start(directory)
    elif arguments.action == "stop":
        if running(directory):
            run(directory, "pg_ctl", "-D", str(DATA), "-m", "fast", "-w", "stop")
        print("DWELLGROUND local PostgreSQL is stopped. Its data has been preserved.")
    else:
        print("running" if running(directory) else "stopped")


if __name__ == "__main__":
    try:
        main()
    except subprocess.TimeoutExpired:
        print(
            "Local database command timed out; inspect .local/postgres/ before retrying.",
            file=sys.stderr,
        )
        sys.exit(1)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Local database setup failed: {error}", file=sys.stderr)
        sys.exit(1)
