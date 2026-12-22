"""Queue viewing reminders and deliver notices to the local test sinks only.

Runs only on a guarded DWELLGROUND local database. No real email or SMS is ever sent:
messages are written to the project's ignored `.local/mail` and `.local/sms` folders.
"""

import argparse
import asyncio
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from app.core.database import migration_heads
from app.services import enquiry, house_alert, notice
from app.services.local_staff import assert_owned_service_database
from app.services.smtp_mail import mailbox_for
from app.services.termii_sms import sms_for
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
                    "Apply the explicit migrations before running a worker."
                )
        if arguments.check:
            print("Local notification worker target verified; nothing delivered.")
            return
        factory = async_sessionmaker(engine, expire_on_commit=False)
        mailbox, sms_mailbox = mailbox_for(settings), sms_for(settings)
        while True:
            try:
                queued = await notice.queue_reminders(factory)
                queued += await house_alert.queue_matches(factory)
                queued += await enquiry.queue_waiting(factory)
                sent = await notice.deliver_due(factory, mailbox, sms_mailbox)
                if arguments.once:
                    print(
                        f"Local notification worker completed; reminders {queued}, finished {sent}."
                    )
                    return
            except (SQLAlchemyError, OSError):
                if arguments.once:
                    raise
                print(
                    "Notification worker unavailable; leases preserve interrupted deliveries.",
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
        help="Guarded synthetic test worker only",
    )
    parser.add_argument("--poll-seconds", type=int, choices=range(5, 61), default=15)
    try:
        asyncio.run(run(parser.parse_args()))
    except KeyboardInterrupt:
        print(
            "Local notification worker stopped; unfinished leases remain recoverable."
        )
    except (SQLAlchemyError, OSError, RuntimeError, ValueError) as error:
        print(
            f"Notification worker stopped safely ({type(error).__name__}); "
            "no credentials or contact details are printed.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
