"""Create a new synthetic staff account only in DWELLGROUND's guarded local dev DB."""

import argparse
import asyncio
import getpass
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from anyio import to_thread
from app.core.config import Settings
from app.core.database import create_database_engine
from app.core.mfa_security import cipher
from app.models.auth import STAFF_ROLES
from app.services.local_mail import LocalMailbox
from app.services.local_staff import assert_owned_staff_database
from app.services.mfa import provision_staff
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker


async def run(arguments) -> None:
    settings = Settings()
    cipher(settings)  # Missing key fails before any user or invitation is created.
    engine = create_database_engine(settings)
    if engine is None:
        raise RuntimeError("Start the isolated development database first.")
    try:
        await assert_owned_staff_database(settings, engine)
        if arguments.check:
            print("Local staff provisioning target verified; no account was created.")
            return
        password = getpass.getpass("New synthetic staff password (hidden): ")
        if password != getpass.getpass("Confirm password (hidden): "):
            raise ValueError("Passwords do not match.")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as database, database.begin():
            token = await provision_staff(
                database,
                email=arguments.email,
                full_name=arguments.name,
                password=password,
                role=arguments.role,
            )
            mailbox = LocalMailbox(settings)
            mailbox.directory = WORKSPACE / ".local/staff-invites"
            await to_thread.run_sync(
                mailbox._write,
                {
                    "email": arguments.email,
                    "role": arguments.role,
                    "bootstrap_token": token,
                    "message": "Local staff setup invitation; expires after 24 hours. No email was sent.",
                },
            )
        print(
            "Synthetic staff account created. Open its invitation in ignored .local/staff-invites/."
        )
        print(
            "Complete /staff-setup using its activation token and an authenticator app."
        )
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the local target without creating an account",
    )
    parser.add_argument("--email")
    parser.add_argument("--name")
    parser.add_argument("--role", choices=sorted(STAFF_ROLES - {"research_analyst"}))
    arguments = parser.parse_args()
    if not arguments.check and not all(
        (arguments.email, arguments.name, arguments.role)
    ):
        parser.error("--email, --name and --role are required unless --check is used")
    try:
        asyncio.run(run(arguments))
    except (HTTPException, SQLAlchemyError, OSError, RuntimeError, ValueError) as error:
        # Validation/database exceptions may contain credentials. Never echo them.
        print(
            f"Local staff provisioning failed ({type(error).__name__}); no credentials are printed.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
