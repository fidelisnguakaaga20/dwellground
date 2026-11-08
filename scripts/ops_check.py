"""Operations check for monitoring and failed-job alerts (F30 first delivery, decision 157).

Checks the guarded project database is reachable and migrated, counts waiting, overdue,
stuck, blocked and failed work in every background queue, checks the retention job is
keeping up, checks the newest sealed local snapshot is within the 24-hour recovery point
and, with --api, that the API's readiness endpoint answers. Prints counts only; never
credentials, identifiers or personal data. Changes nothing.

With --live-test it checks the separate live-test database and its snapshots in
.local/live-test/recovery instead (decision 170), connecting as the schema owner from the
ignored live-test settings file.

Exit codes for a scheduler or monitor: 0 all well, 1 attention needed, 2 the check could
not run.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from app.core.database import migration_heads
from app.services import operations
from app.services.local_staff import (
    assert_owned_live_test_database,
    assert_owned_staff_database,
)
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

SNAPSHOTS = WORKSPACE / ".local/recovery"
LIVE_SNAPSHOTS = WORKSPACE / ".local/live-test/recovery"
LIVE_ENV = WORKSPACE / ".local/live-test/live-test.env"


def live_owner():
    """The schema owner's address for the live-test database, from its settings file."""
    if LIVE_ENV.exists():
        for line in LIVE_ENV.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "DWELLGROUND_MIGRATION_DATABASE_URL" and value.strip():
                return SecretStr(value.strip())
    raise RuntimeError("Run live_test.py setup first.")


def api_ready(base: str) -> bool:
    parts = urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.query:
        raise ValueError("Give the API origin as http(s)://host[:port].")
    try:
        with urlopen(base.rstrip("/") + "/api/v1/health/ready", timeout=10) as response:
            return response.status == 200
    except HTTPError:
        return False
    except (URLError, OSError):
        return False


async def run(arguments) -> int:
    live = getattr(arguments, "live_test", False)
    if live and arguments.test_database:
        raise ValueError("Choose either --live-test or --test-database.")
    settings = None if live else Settings()
    address = live_owner() if live else settings.database_url
    if address is None:
        raise RuntimeError("Configure the project local database first.")
    engine = create_async_engine(address.get_secret_value(), poolclass=NullPool)
    try:
        if live:
            await assert_owned_live_test_database(address, engine)
        elif arguments.test_database:
            from tests.auth.support import assert_owned_auth_database

            if settings.environment != "test":
                raise RuntimeError("The synthetic check requires the test environment.")
            await assert_owned_auth_database(engine, settings.database_url)
        else:
            await assert_owned_staff_database(settings, engine)
        async with engine.connect() as connection:
            heads = set(
                (
                    await connection.execute(
                        text("SELECT version_num FROM alembic_version")
                    )
                ).scalars()
            )
        if heads != migration_heads():
            raise RuntimeError(
                "Apply the explicit migrations before checking operations."
            )
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as database:
            result = await operations.status(
                database,
                None
                if arguments.no_backups
                else (LIVE_SNAPSHOTS if live else SNAPSHOTS),
                offsite=Path(arguments.offsite) if arguments.offsite else None,
            )
    finally:
        await engine.dispose()
    if arguments.api:
        ready = api_ready(arguments.api)
        result["api_ready"] = ready
        if not ready:
            result["attention"].append("api: readiness check did not answer ready")
    if arguments.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"Operations check{' of the live test' if live else ''} at "
            f"{result['checked_at']} (counts only; nothing changed)"
        )
        for name, counts in result["queues"].items():
            summary = ", ".join(
                f"{key.replace('_', ' ')} {value}" for key, value in counts.items()
            )
            print(f"  {name}: {summary}")
        print(f"  retention items overdue: {result['retention_overdue']}")
        if not arguments.no_backups:
            age = result["backup_age_hours"]
            print(f"  newest snapshot age: {'none' if age is None else f'{age} hours'}")
        if arguments.offsite:
            age = result["offsite_age_hours"]
            print(
                f"  newest off-device copy age: {'none' if age is None else f'{age} hours'}"
            )
        if result["attention"]:
            print("Attention needed:")
            for line in result["attention"]:
                print(f"  - {line}")
        else:
            print("All well.")
    return 1 if result["attention"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Machine-readable output")
    parser.add_argument("--api", help="Also check this API origin's readiness endpoint")
    parser.add_argument(
        "--no-backups", action="store_true", help="Skip the local snapshot age check"
    )
    parser.add_argument(
        "--offsite",
        metavar="FOLDER",
        help="Also check the newest encrypted off-device copy in this folder",
    )
    parser.add_argument(
        "--live-test",
        action="store_true",
        help="Check the separate live-test database and its snapshots instead",
    )
    parser.add_argument(
        "--test-database",
        action="store_true",
        help="Guarded synthetic test database only",
    )
    try:
        raise SystemExit(asyncio.run(run(parser.parse_args())))
    except (SQLAlchemyError, OSError, RuntimeError, ValueError) as error:
        print(
            f"Operations check could not run ({type(error).__name__}); "
            "no credentials or personal data are printed.",
            file=sys.stderr,
        )
        raise SystemExit(2) from None
