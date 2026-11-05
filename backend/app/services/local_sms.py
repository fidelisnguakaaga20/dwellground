"""Local SMS test sink; only Ofcom's reserved fictional mobile range is accepted."""

from datetime import UTC, datetime

from app.core.config import Settings
from app.core.phone_security import normalize_test_phone
from app.services.local_mail import LocalMailbox


class LocalSmsMailbox(LocalMailbox):
    def __init__(self, settings: Settings):
        super().__init__(settings)
        from app.core.config import BACKEND_DIRECTORY

        self.directory = BACKEND_DIRECTORY.parent / settings.local_sms_mailbox

    async def deliver_notice(self, phone: str, text: str, link: str) -> None:
        from anyio import to_thread

        message = {
            "recipient": normalize_test_phone(phone),
            "purpose": "notice",
            "created_at": datetime.now(UTC).isoformat(),
            "link": f"{self.origin}{link}",
            "message": f"{text} Local test only. No SMS was sent.",
        }
        await to_thread.run_sync(self._write, message)

    async def deliver_code(self, phone: str, code: str, challenge_id: str) -> None:
        from anyio import to_thread

        phone = normalize_test_phone(phone)
        message = {
            "recipient": phone,
            "purpose": "verify_phone",
            "code": code,
            "challenge_id": challenge_id,
            "created_at": datetime.now(UTC).isoformat(),
            "message": "Local test only. Code expires in five minutes. No SMS was sent.",
        }
        await to_thread.run_sync(self._write, message)
