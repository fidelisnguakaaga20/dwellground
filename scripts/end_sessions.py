"""Sign everyone out at once, for breach containment (F30, decision 162).

Without --apply it only counts the active signed-in sessions and changes nothing.
With --apply it revokes them in one transaction and records one sign-out-everywhere
audit entry per person. --scope staff limits it to staff accounts. People simply sign
in again; their accounts, roles and data are unchanged. Anonymous visitor sessions are
left alone. Prints counts only, never names, emails, identifiers or credentials.
"""

import argparse
import asyncio
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from app.services.local_staff import assert_owned_staff_database
from app.services.session_revocation import SCOPES, active_sessions, end_sessions
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool


async def run(arguments) -> dict:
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
            if arguments.apply:
                return {"ended": True, **await end_sessions(database, arguments.scope)}
            return {"ended": False, **await active_sessions(database, arguments.scope)}
    finally:
        await engine.dispose()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--scope", choices=SCOPES, default="all")
    parser.add_argument("--apply", action="store_true", help="Revoke the sessions")
    parser.add_argument(
        "--test-database",
        action="store_true",
        help="Guarded synthetic test database only",
    )
    arguments = parser.parse_args(argv)
    result = asyncio.run(run(arguments))
    who = "staff" if arguments.scope == "staff" else "signed-in"
    if result["ended"]:
        print(
            f"Ended {result['sessions']} active {who} sessions held by "
            f"{result['people']} people. They sign in again; nothing else changed."
        )
    else:
        print(
            f"{result['sessions']} active {who} sessions held by {result['people']} "
            "people. Nothing changed; add --apply to end them."
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, SQLAlchemyError) as error:
        name = type(error).__name__
        detail = "" if isinstance(error, SQLAlchemyError) else f": {error}"
        print(f"Sessions were not changed ({name}){detail}", file=sys.stderr)
        raise SystemExit(1) from None
