"""Real phone codes through Termii (decision 213).

Only phone verification codes are sent for real. Made-up test numbers (+447700900xxx) still
go to the local test sink, so testers keep working and Termii never sees them. Phone
notices stay local-only until the founder decides to pay for them. Failures are raised
without Termii's reply, which can quote the number or the key.
"""

from urllib.parse import urlsplit

import httpx

from app.core.config import Settings
from app.core.phone_security import is_test_phone
from app.services.local_sms import LocalSmsMailbox

TIMEOUT = 15
SEND_PATH = "/api/sms/send"


class SmsUnavailable(OSError):
    """Termii could not take the message; carries no provider text."""


def code_text(code: str, origin: str = "") -> str:
    """The code text; on a secure site it ends with the line phones use to fill it in.

    Decision 238: Android Chrome (WebOTP) offers to fill the code with one tap and iPhone
    suggests it above the keyboard, but only on the site named here, so a copycat site
    cannot get the code filled in.
    """
    text = f"Your DWELLGROUND code is {code}. It expires in 5 minutes. Do not share it."
    site = urlsplit(origin)
    if site.scheme == "https" and site.hostname:
        text += f"\n\n@{site.netloc} #{code}"
    return text


class TermiiSms:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.local = LocalSmsMailbox(settings)
        self.transport = transport

    async def deliver_code(self, phone: str, code: str, challenge_id: str) -> None:
        if is_test_phone(phone):
            await self.local.deliver_code(phone, code, challenge_id)
            return
        body = {
            "api_key": self.settings.termii_api_key.get_secret_value(),
            "to": phone.removeprefix("+"),
            "from": self.settings.termii_sender,
            "sms": code_text(code, self.settings.auth_link_origin),
            "type": "plain",
            # The transactional route reaches numbers that block promotional texts (DND).
            "channel": "dnd",
        }
        url = self.settings.termii_base_url.rstrip("/") + SEND_PATH
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=self.transport) as client:
                response = await client.post(url, json=body)
        except httpx.HTTPError:
            raise SmsUnavailable("sms_unavailable") from None
        if not response.is_success:
            raise SmsUnavailable("sms_refused")

    async def deliver_notice(self, phone: str, text: str, link: str) -> None:
        if is_test_phone(phone):
            await self.local.deliver_notice(phone, text, link)
            return
        # Paid notices are a separate founder decision; the worker records this as unsupported.
        raise ValueError("Phone notices are not sent to real numbers yet.")


def sms_for(settings: Settings):
    return TermiiSms(settings) if settings.sms_enabled else LocalSmsMailbox(settings)
