"""Run the durable photo worker only on a guarded DWELLGROUND local database."""

import argparse
import asyncio
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from app.core.database import migration_heads
from app.services.evidence_render import run_one as render_evidence
from app.services.evidence_scan import run_one as scan_evidence
from app.services.local_staff import assert_owned_service_database
from app.services.media import run_one
from app.services.visit_photo_render import run_one as render_visit_photos
from app.services.visit_photo_scan import run_one as scan_visit_photos
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool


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
                    "The synthetic worker requires the test environment."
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
                    "Apply the explicit media migrations before running a worker."
                )
        if arguments.check:
            print("Local media worker target verified; no jobs processed.")
            return
        factory = async_sessionmaker(engine, expire_on_commit=False)
        while True:
            try:
                worked = await run_one(factory, settings)
                worked = await scan_evidence(factory, settings) or worked
                worked = await scan_visit_photos(factory, settings) or worked
                worked = await render_evidence(factory, settings) or worked
                worked = await render_visit_photos(factory, settings) or worked
                if arguments.once:
                    print(
                        f"Local media worker completed; jobs processed: {int(worked)}."
                    )
                    return
            except (SQLAlchemyError, OSError):
                if arguments.once:
                    raise
                print(
                    "Media worker operation unavailable; leases preserve interrupted work.",
                    flush=True,
                )
            await asyncio.sleep(arguments.poll_seconds)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--test-database",
        action="store_true",
        help="Guarded synthetic browser/test worker only",
    )
    parser.add_argument("--poll-seconds", type=int, choices=range(1, 31), default=2)
    try:
        asyncio.run(run(parser.parse_args()))
    except KeyboardInterrupt:
        print("Local media worker stopped; unfinished leases remain recoverable.")
    except (SQLAlchemyError, OSError, RuntimeError, ValueError) as error:
        print(
            f"Media worker stopped safely ({type(error).__name__}); no credentials or file contents are printed.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
