"""Real email through an SMTP relay (decision 196).

Plain-text messages only, sent over TLS (465) or STARTTLS (587) with certificate checks.
The made-up tester addresses (example.org and friends) still go to the local test sink,
so testers keep working and the relay never sees undeliverable addresses. Failures are
raised without the relay's reply, which can quote recipients.
"""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from anyio import to_thread

from app.core.config import Settings
from app.services.local_mail import LocalMailbox, email_path, email_text, synthetic_recipient

SUBJECTS = {
    "verify_email": "Confirm your email for DWELLGROUND",
    "reset_password": "Reset your DWELLGROUND password",
    "password_changed": "Your DWELLGROUND password was changed",
    "staff_invite": "Your DWELLGROUND staff invitation",
    "staff_mfa_reset": "Your DWELLGROUND authenticator was reset",
}
FOOTER = (
    "\n--\nDWELLGROUND, run by NGU Top Products and Services.\n"
    "You get this email because of your DWELLGROUND account. If you did not ask for it, "
    "you can ignore it.\n"
)
TIMEOUT = 20


class MailUnavailable(OSError):
    """The relay could not take the message; carries no relay text."""


class SmtpMailbox:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.origin = settings.auth_link_origin
        self.local = LocalMailbox(settings)

    def can_deliver(self, email: str) -> bool:
        # Real addresses go to the relay; made-up tester addresses to the local sink.
        return True

    async def deliver(self, email: str, purpose: str, secret: str | None = None) -> None:
        if synthetic_recipient(email):
            return await self.local.deliver(email, purpose, secret)
        # The token stays in the fragment, so it never reaches server logs or Referer.
        link = f"{self.origin}{email_path(purpose)}#token={secret}" if secret is not None else None
        body = email_text(purpose).strip() + (f"\n\n{link}\n" if link else "\n") + FOOTER
        subject = SUBJECTS.get(purpose, "A message from DWELLGROUND")
        await to_thread.run_sync(self._send, email, subject, body)

    async def deliver_notice(self, email: str, text: str, link: str) -> None:
        if synthetic_recipient(email):
            return await self.local.deliver_notice(email, text, link)
        body = f"{text}\n\n{self.origin}{link}\n" + FOOTER
        await to_thread.run_sync(self._send, email, "News about your DWELLGROUND account", body)

    def message(self, recipient: str, subject: str, body: str) -> EmailMessage:
        sender = self.settings.mail_from
        message = EmailMessage()
        message["From"] = formataddr(("DWELLGROUND", sender))
        message["To"] = recipient
        message["Subject"] = subject
        message["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[1])
        message.set_content(body)
        return message

    def _send(self, recipient: str, subject: str, body: str) -> None:
        settings = self.settings
        context = ssl.create_default_context()
        try:
            if settings.smtp_port == 465:
                client = smtplib.SMTP_SSL(settings.smtp_host, 465, timeout=TIMEOUT, context=context)
            else:
                client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT)
            with client:
                if settings.smtp_port != 465:
                    client.starttls(context=context)
                client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                client.send_message(self.message(recipient, subject, body))
        except OSError, smtplib.SMTPException:
            raise MailUnavailable("The email relay did not accept the message.") from None


def mailbox_for(settings: Settings):
    return SmtpMailbox(settings) if settings.smtp_enabled else LocalMailbox(settings)
