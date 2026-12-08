import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.phone import PhoneConfirmInput, PhoneRequestInput
from app.services.local_sms import LocalSmsMailbox


@pytest.mark.parametrize(
    "phone",
    [
        # Decision 213: Nigerian mobiles are now accepted here; the API refuses them until
        # Termii is set up (tests/auth/test_phone.py). Other numbers stay refused.
        "+15551234567",
        "+2341234567890",
        "+447700899999",
        "+447700901000",
        "07700900123",
        "+447700900123<script>",
        "+４４７７００９００１２３",
    ],
)
def test_only_nigerian_or_reserved_test_numbers_are_accepted(phone):
    with pytest.raises(ValidationError):
        PhoneRequestInput(phone=phone, password="Synthetic password")


@pytest.mark.parametrize(
    "code", ["1234567", "123456789", "１２３４５６７８", "1234567x", " 12345678"]
)
def test_otp_requires_exactly_eight_ascii_digits_without_echoing(code):
    with pytest.raises(ValidationError) as failure:
        PhoneConfirmInput(code=code)
    assert code not in str(failure.value)


@pytest.mark.parametrize("key", ["short", "!" * 43, "x" * 129])
def test_otp_secret_validation_does_not_expose_key(key):
    with pytest.raises(ValidationError) as failure:
        Settings(_env_file=None, phone_otp_key=key)
    assert key not in str(failure.value)


def test_sms_mailbox_cannot_escape_ignored_workspace_paths():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, local_sms_mailbox="../outside")


async def test_sms_sink_independently_refuses_real_phone_number():
    mailbox = LocalSmsMailbox(Settings(_env_file=None))
    with pytest.raises(ValueError, match="not open yet"):
        await mailbox.deliver_code("+2348012345678", "01234567", "synthetic-id")
