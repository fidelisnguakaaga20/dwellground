"""Filesystem-only synthetic email sink. No network or public inbox API."""

import json
import os
import uuid
from datetime import UTC, datetime

from anyio import to_thread

from app.core.config import BACKEND_DIRECTORY, Settings


def synthetic_recipient(email: str) -> bool:
    return email.rsplit("@", 1)[-1] in {"example.com", "example.net", "example.org"}


class LocalMailbox:
    def __init__(self, settings: Settings):
        self.directory = BACKEND_DIRECTORY.parent / settings.local_mailbox
        self.origin = settings.auth_link_origin

    async def deliver(self, email: str, purpose: str, secret: str | None = None) -> None:
        if not synthetic_recipient(email):
            raise ValueError(
                "Only reserved synthetic email domains are supported by the test sink."
            )
        path = "/verify-email" if purpose == "verify_email" else "/reset-password"
        # Fragment is never sent in HTTP requests, server access logs, or Referer.
        message = {
            "recipient": email,
            "purpose": purpose,
            "created_at": datetime.now(UTC).isoformat(),
            "link": f"{self.origin}{path}#token={secret}" if secret is not None else None,
            "message": (
                "Your DWELLGROUND password was changed. Sign in with your new password. "
                if purpose == "password_changed"
                else "Confirm your email within 24 hours. "
                if purpose == "verify_email"
                else "Reset your password within 15 minutes. "
            )
            + "Local test message only. No real email was sent.",
        }
        await to_thread.run_sync(self._write, message)

    async def deliver_notice(self, email: str, text: str, link: str) -> None:
        if not synthetic_recipient(email):
            raise ValueError(
                "Only reserved synthetic email domains are supported by the test sink."
            )
        message = {
            "recipient": email,
            "purpose": "notice",
            "created_at": datetime.now(UTC).isoformat(),
            "link": f"{self.origin}{link}",
            "message": f"{text} Local test message only. No real email was sent.",
        }
        await to_thread.run_sync(self._write, message)

    def _write(self, message: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        destination = self.directory / f"{uuid.uuid4()}.json"
        temporary = destination.with_suffix(".tmp")
        try:
            with temporary.open("x", encoding="utf-8") as output:
                os.chmod(temporary, 0o600)
                json.dump(message, output)
                output.flush()
                os.fsync(output.fileno())
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
