"""Filesystem-only synthetic email sink. No network or public inbox API."""

import json
import os
import uuid
from datetime import UTC, datetime

from anyio import to_thread

from app.core.config import BACKEND_DIRECTORY, Settings


def synthetic_recipient(email: str) -> bool:
    return email.rsplit("@", 1)[-1] in {"example.com", "example.net", "example.org"}


def email_path(purpose: str) -> str:
    return {"verify_email": "/verify-email", "staff_invite": "/staff-setup"}.get(
        purpose, "/staff-setup" if purpose == "staff_mfa_reset" else "/reset-password"
    )


def email_text(purpose: str) -> str:
    return (
        "Your DWELLGROUND password was changed. Sign in with your new password. "
        if purpose == "password_changed"
        else "Confirm your email within 24 hours. "
        if purpose == "verify_email"
        else "You have been invited to DWELLGROUND staff. Choose a password and set up "
        "your authenticator within 24 hours. "
        if purpose == "staff_invite"
        else "Your authenticator was reset. Set up a new one with your password within "
        "24 hours. If you did not ask for this, tell your administrator. "
        if purpose == "staff_mfa_reset"
        else "Reset your password within 15 minutes. "
    )


class LocalMailbox:
    def __init__(self, settings: Settings):
        self.directory = BACKEND_DIRECTORY.parent / settings.local_mailbox
        self.origin = settings.auth_link_origin

    def can_deliver(self, email: str) -> bool:
        return synthetic_recipient(email)

    async def deliver(self, email: str, purpose: str, secret: str | None = None) -> None:
        if not synthetic_recipient(email):
            raise ValueError(
                "Only reserved synthetic email domains are supported by the test sink."
            )
        # Fragment is never sent in HTTP requests, server access logs, or Referer.
        message = {
            "recipient": email,
            "purpose": purpose,
            "created_at": datetime.now(UTC).isoformat(),
            "link": f"{self.origin}{email_path(purpose)}#token={secret}"
            if secret is not None
            else None,
            "message": email_text(purpose) + "Local test message only. No real email was sent.",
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
