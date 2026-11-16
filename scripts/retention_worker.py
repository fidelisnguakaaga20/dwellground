"""Apply the proposed retention schedule to a guarded DWELLGROUND local database.

Anonymises accounts whose 30-day closure grace has ended, deletes bare drafts untouched
for 12 months, retires linked stale drafts, rejected applications (12 months) and ended
listings (2 years), deletes identity/authority document and visit-photo files 90 days
after the review decision, clears private notes from reports closed for 2 years and
deletes sign-in logs older than 12 months. Every file deletion is recorded before the
file is removed. --report only counts what is due. Runs only against the project's own
local database (or the guarded synthetic test database with --test-database).
Idempotent: running it twice changes nothing more. Periods are proposed, not legally
approved (decision 150).
"""

import argparse
import asyncio
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from app.core.database import migration_heads
from app.services import retention
from app.services.local_staff import assert_owned_service_database
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Unbatched deletes run in one statement; only batched steps decide whether to loop.
UNBATCHED = {"sign_in_logs", "stay_answers"}


async def run(arguments):
    settings = Settings()
    if settings.database_url is None:
        raise RuntimeError("Configure the project local database first.")
    engine = create_async_engine(
        settings.database_url.get_secret_value(), poolclass=NullPool
    )
    try:
        if arguments.test_database:
            from tests.auth.support import assert_owned_auth_database

            if settings.environment != "test":
                raise RuntimeError(
                    "The synthetic retention job requires the test environment."
                )
            await assert_owned_auth_database(engine, settings.database_url)
        else:
            await assert_owned_service_database(settings, engine)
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
                    "Apply the explicit migrations before running the job."
                )
        if arguments.check:
            print("Local retention job target verified; nothing changed.")
            return
        factory = async_sessionmaker(engine, expire_on_commit=False)
        if arguments.report:
            async with factory() as database:
                counts = await retention.due(database)
            print("Due under the retention schedule (counts only; nothing changed):")
            for name, value in counts.items():
                print(f"  {name.replace('_', ' ')}: {value}")
            return
        totals: dict[str, int] = {}
        while True:
            counts = await retention.run_once(factory, settings=settings)
            for name, value in counts.items():
                totals[name] = totals.get(name, 0) + value
            batched = [value for name, value in counts.items() if name not in UNBATCHED]
            if max(batched) < retention.BATCH:
                break
        print(
            f"Retention job completed; {totals['anonymised']} closed accounts anonymised, "
            f"{totals['drafts']} stale drafts deleted, {totals['retired']} listings retired, "
            f"{totals['evidence']} documents/visit photos had their files deleted, "
            f"{totals['reports']} closed reports cleared of private notes, "
            f"{totals['sign_in_logs']} old sign-in log entries deleted, "
            f"{totals['stay_answers']} old short-stay answers deleted."
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--report", action="store_true", help="Count what is due; change nothing"
    )
    parser.add_argument(
        "--test-database",
        action="store_true",
        help="Guarded synthetic test database only",
    )
    try:
        asyncio.run(run(parser.parse_args()))
    except (SQLAlchemyError, OSError, RuntimeError, ValueError) as error:
        print(
            f"Retention job stopped safely ({type(error).__name__}); "
            "no credentials or personal data are printed.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
