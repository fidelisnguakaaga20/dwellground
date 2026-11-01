"""Open a local synthetic challenge in the browser without printing its bearer link."""

import argparse
import asyncio
import json
import re
import sys
import webbrowser
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "backend"))

from app.core.config import Settings
from app.services.local_mail import synthetic_recipient
from app.services.local_staff import assert_owned_staff_database
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


def valid_link(link, origin, purpose):
    if not isinstance(link, str) or len(link) > 512:
        raise ValueError("Invalid local message link.")
    parsed, expected = urlsplit(link), urlsplit(origin)
    path = "/verify-email" if purpose == "verify_email" else "/reset-password"
    fields = parse_qsl(parsed.fragment, keep_blank_values=True, strict_parsing=True)
    if (
        parsed.scheme != expected.scheme
        or parsed.netloc != expected.netloc
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username
        or parsed.password
        or parsed.path != path
        or parsed.query
        or len(fields) != 1
        or fields[0][0] != "token"
        or re.fullmatch(r"[A-Za-z0-9_-]{43}", fields[0][1]) is None
    ):
        raise ValueError("Refusing an unexpected local message destination.")
    return link


def latest_link(directory, email, purpose, origin, now=None):
    if not synthetic_recipient(email):
        raise ValueError("Use an example.com, example.net or example.org test account.")
    if not directory.exists():
        raise ValueError(
            "No local messages yet. Request a link for your synthetic account."
        )
    now = now or datetime.now(UTC)
    candidates = []
    for count, path in enumerate(directory.glob("*.json"), start=1):
        if count > 1000:
            raise ValueError("Local mailbox exceeds the helper's inspection bound.")
        info = path.lstat()
        if (
            path.is_symlink()
            or not path.is_file()
            or getattr(info, "st_file_attributes", 0) & 0x400
        ):
            raise ValueError("Refusing a linked or non-file local message.")
        with path.open("rb") as source:
            data = source.read(16385)
        if len(data) > 16384:
            raise ValueError("Local message exceeds the helper's size bound.")
        message = json.loads(data)
        if not isinstance(message, dict):
            raise TypeError("Invalid local message.")
        if not isinstance(message.get("recipient"), str):
            raise TypeError("Invalid local recipient.")
        if (
            message.get("recipient", "").casefold() != email.casefold()
            or message.get("purpose") != purpose
        ):
            continue
        created = datetime.fromisoformat(message["created_at"])
        lifetime = (
            timedelta(minutes=15)
            if purpose == "reset_password"
            else timedelta(hours=24)
        )
        if created.tzinfo is None or created > now + timedelta(seconds=60):
            raise ValueError("Invalid local message date.")
        if now - created < lifetime:
            candidates.append(
                (created, valid_link(message.get("link"), origin, purpose))
            )
    if not candidates:
        raise ValueError(
            "No current matching message. Request a new link for that synthetic account."
        )
    return max(candidates, key=lambda item: item[0])[1]


async def open_mail(arguments):
    email = (arguments.email or input("Synthetic account email: ")).strip().casefold()
    if not synthetic_recipient(email) or "@" not in email:
        raise ValueError(
            "Only reserved synthetic email addresses receive local messages; Gmail is not connected."
        )
    settings = Settings()
    if settings.database_url is None:
        raise ValueError("Configure the project's local development database first.")
    engine = create_async_engine(
        settings.database_url.get_secret_value(), poolclass=NullPool
    )
    try:
        await assert_owned_staff_database(settings, engine)
    finally:
        await engine.dispose()
    directory = (WORKSPACE / settings.local_mailbox).resolve()
    if not any(
        directory.is_relative_to(WORKSPACE / folder) and directory != WORKSPACE / folder
        for folder in (".local", ".cache")
    ):
        raise ValueError("Mailbox must stay inside this project's ignored storage.")
    purpose = "reset_password" if arguments.purpose == "reset" else "verify_email"
    link = latest_link(directory, email, purpose, settings.auth_link_origin)
    if not webbrowser.open(link, new=2):
        raise ValueError(
            "The local browser could not open. See README local mailbox instructions."
        )
    print(
        "Opened the local test message. Confirm it in the browser; the link is not printed here."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--email", help="Reserved synthetic account email; prompts when omitted"
    )
    parser.add_argument("--purpose", choices=("verify", "reset"), default="verify")
    try:
        asyncio.run(open_mail(parser.parse_args()))
    except (OSError, ValueError, KeyError, TypeError, SQLAlchemyError, EOFError):
        print(
            "Could not open a current local test message. Use a registered example.com/.net/.org account, request a fresh link, and check the local database/mailbox. No real email is sent.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
