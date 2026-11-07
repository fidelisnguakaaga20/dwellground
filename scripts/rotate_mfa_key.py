"""Change the key protecting staff authenticator secrets, safely (F30, decision 162).

  status     Count how many stored secrets each key can read. Changes nothing.
  begin      Generate a new key in ignored backend/.env and keep the old one as the
             previous key, so every secret stays readable. Then restart the API.
  reencrypt  Rewrite every secret still under the previous key with the new key, in one
             locked transaction. Refuses if any secret is unreadable with both keys.
  finish     Remove the previous key, only when every secret reads with the new key.
             Then restart the API.

Staff keep their authenticators throughout; nobody re-enrols. Run status first and
after each step. Prints counts only, never keys or secrets.
"""

import argparse
import asyncio
import base64
import secrets
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))
sys.path.insert(0, str(WORKSPACE / "scripts"))

from app.core.config import Settings
from app.services.local_staff import assert_owned_staff_database
from app.services.mfa_rotation import key_status, reencrypt
from dev_database import ENV_FILE, atomic_write_env
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

CURRENT = "DWELLGROUND_MFA_ENCRYPTION_KEY"
PREVIOUS = "DWELLGROUND_MFA_PREVIOUS_ENCRYPTION_KEY"


def env_values(content):
    values = {}
    for line in content.splitlines():
        if line and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def with_values(content, updates):
    """Set (or, with None, remove) whole KEY=value lines; keep every other line."""
    lines, seen = [], set()
    for line in content.splitlines():
        key = line.split("=", 1)[0].strip() if "=" in line else None
        if key in updates and not line.lstrip().startswith("#"):
            seen.add(key)
            if updates[key] is not None:
                lines.append(f"{key}={updates[key]}")
            continue
        lines.append(line)
    lines += [
        f"{key}={value}"
        for key, value in updates.items()
        if key not in seen and value is not None
    ]
    return "\n".join(lines) + "\n"


def begin(env_file=ENV_FILE):
    content = env_file.read_text(encoding="utf-8-sig") if env_file.exists() else ""
    values = env_values(content)
    if not values.get(CURRENT):
        raise RuntimeError("No current MFA key in backend/.env; nothing changed.")
    if values.get(PREVIOUS):
        raise RuntimeError(
            "A key change is already in progress; run reencrypt and finish first."
        )
    new = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    atomic_write_env(
        env_file, with_values(content, {CURRENT: new, PREVIOUS: values[CURRENT]})
    )


def finish(counts, env_file=ENV_FILE):
    if counts["previous_key_only"] or counts["unreadable"]:
        raise RuntimeError(
            "Some secrets still need the previous key; run reencrypt first. Nothing changed."
        )
    content = env_file.read_text(encoding="utf-8-sig")
    if not env_values(content).get(PREVIOUS):
        raise RuntimeError("No key change is in progress; nothing changed.")
    atomic_write_env(env_file, with_values(content, {PREVIOUS: None}))


async def database_step(settings, step, *, test_database=False):
    if settings.database_url is None:
        raise RuntimeError("Configure the project local database first.")
    engine = create_async_engine(
        settings.database_url.get_secret_value(), poolclass=NullPool
    )
    try:
        if test_database:
            from tests.auth.support import assert_owned_auth_database

            if settings.environment != "test":
                raise RuntimeError("The synthetic run requires the test environment.")
            await assert_owned_auth_database(engine, settings.database_url)
        else:
            try:
                await assert_owned_staff_database(settings, engine)
            except RuntimeError:
                raise RuntimeError(
                    "Refusing: this runs only on the project's own development database."
                ) from None
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as database, database.begin():
            return await step(database, settings)
    finally:
        await engine.dispose()


def describe(counts):
    return (
        f"{counts['secrets']} stored authenticator secrets: {counts['current_key']} "
        f"read with the current key, {counts['previous_key_only']} only with the "
        f"previous key, {counts['unreadable']} unreadable."
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("status", "begin", "reencrypt", "finish"))
    arguments = parser.parse_args(argv)
    if arguments.command == "begin":
        begin()
        print(
            "New MFA key written to ignored backend/.env; the old key is kept as the "
            "previous key. Restart the API and workers, then run reencrypt."
        )
        return 0
    settings = Settings()
    if arguments.command == "reencrypt":
        result = asyncio.run(database_step(settings, reencrypt))
        print(
            f"Rewrote {result['rewritten']} of {result['secrets']} secrets under the "
            "current key. Run status, then finish."
        )
        return 0
    counts = asyncio.run(database_step(settings, key_status))
    if arguments.command == "status":
        print(describe(counts))
        return 1 if counts["unreadable"] else 0
    finish(counts)
    print(
        "Previous MFA key removed from backend/.env. Restart the API and workers. "
        + describe(counts)
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, SQLAlchemyError) as error:
        name = type(error).__name__
        detail = "" if isinstance(error, SQLAlchemyError) else f": {error}"
        print(f"The MFA key was not changed ({name}){detail}", file=sys.stderr)
        raise SystemExit(1) from None
