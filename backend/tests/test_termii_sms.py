"""Decision 213: real phone codes through Termii; test numbers never leave the server."""

import json
import shutil
import uuid

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIRECTORY, Settings
from app.core.phone_security import normalize_phone
from app.services.local_sms import LocalSmsMailbox
from app.services.termii_sms import SmsUnavailable, TermiiSms, code_text, sms_for

KEY = "synthetic-termii-key-0001"


@pytest.fixture
def tmp_path():
    """A throwaway folder inside the ignored .cache, as local files must be."""
    folder = BACKEND_DIRECTORY.parent / ".cache" / f"termii-test-{uuid.uuid4().hex}"
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def settings(folder, **extra):
    return Settings(
        environment="test",
        local_sms_mailbox=str((folder / "sms").relative_to(BACKEND_DIRECTORY.parent)),
        termii_api_key=KEY,
        termii_sender="DWELLGRND",
        **extra,
    )


@pytest.mark.parametrize(
    "value,expected",
    [
        ("0803 123 4567", "+2348031234567"),
        ("+234 803 123 4567", "+2348031234567"),
        ("2347031128081", "+2347031128081"),
        ("0901-234-5678", "+2349012345678"),
        ("+447700900123", "+447700900123"),
    ],
)
def test_nigerian_mobiles_and_test_numbers_are_accepted(value, expected):
    assert normalize_phone(value) == expected


@pytest.mark.parametrize("value", ["+2341234567890", "0612345678", "+15551234567", "abc", "080"])
def test_other_numbers_are_refused_plainly(value):
    with pytest.raises(ValueError, match="Nigerian mobile number"):
        normalize_phone(value)


def test_termii_needs_key_and_sender_together_and_a_termii_address():
    with pytest.raises(ValidationError, match="both the Termii"):
        Settings(environment="test", termii_api_key=KEY)
    with pytest.raises(ValidationError, match="termii.com"):
        Settings(
            environment="test",
            termii_api_key=KEY,
            termii_sender="DWELLGRND",
            termii_base_url="https://evil.example.org",
        )
    assert not Settings(environment="test").sms_enabled


def test_sms_for_picks_termii_only_when_configured(tmp_path):
    assert isinstance(sms_for(Settings(environment="test")), LocalSmsMailbox)
    assert isinstance(sms_for(settings(tmp_path)), TermiiSms)


async def test_real_numbers_go_to_termii_on_the_transactional_route(tmp_path):
    seen = []

    def handler(request):
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"message": "Successfully Sent"})

    sender = TermiiSms(settings(tmp_path), transport=httpx.MockTransport(handler))
    await sender.deliver_code("+2348031234567", "123456", "challenge")
    [(url, body)] = seen
    assert url == "https://v3.api.termii.com/api/sms/send"
    assert body == {
        "api_key": KEY,
        "to": "2348031234567",
        "from": "DWELLGRND",
        "sms": code_text("123456"),
        "type": "plain",
        "channel": "dnd",
    }
    assert "DWELLGROUND" in body["sms"] and "5 minutes" in body["sms"]


async def test_test_numbers_stay_local_and_never_reach_termii(tmp_path):
    def handler(request):
        raise AssertionError("Termii must not be called for test numbers")

    sender = TermiiSms(settings(tmp_path), transport=httpx.MockTransport(handler))
    await sender.deliver_code("+447700900123", "123456", "challenge")
    written = list((tmp_path / "sms").glob("*.json"))
    assert len(written) == 1


async def test_failures_raise_without_termii_text(tmp_path):
    def refused(request):
        return httpx.Response(400, json={"message": f"bad key {KEY} for 2348031234567"})

    def broken(request):
        raise httpx.ConnectError(f"cannot reach with {KEY}")

    for handler in (refused, broken):
        sender = TermiiSms(settings(tmp_path), transport=httpx.MockTransport(handler))
        with pytest.raises(SmsUnavailable) as caught:
            await sender.deliver_code("+2348031234567", "123456", "challenge")
        assert KEY not in str(caught.value) and "2348031234567" not in str(caught.value)
        assert caught.value.__cause__ is None


async def test_phone_notices_to_real_numbers_stay_unsent(tmp_path):
    sender = TermiiSms(settings(tmp_path))
    with pytest.raises(ValueError):
        await sender.deliver_notice("+2348031234567", "Notice", "/account")


def test_code_text_names_the_site_only_on_a_secure_origin():
    # Decision 238: the last line lets phones fill the code in on this site only.
    live = code_text("123456", "https://dwellground.com")
    assert live.endswith("\n\n@dwellground.com #123456")
    assert live.startswith("Your DWELLGROUND code is 123456.")
    assert len(live) <= 160
    assert "@" not in code_text("123456", "http://127.0.0.1:3000")
    assert "@" not in code_text("123456")
