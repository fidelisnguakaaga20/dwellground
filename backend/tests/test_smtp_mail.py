"""Decision 196: real email through an SMTP relay, with a stand-in relay (nothing is sent)."""

import json
import shutil
import smtplib
import uuid

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import BACKEND_DIRECTORY, Settings
from app.services import smtp_mail
from app.services.local_mail import LocalMailbox

RELAY = {
    "smtp_host": "smtp-relay.example.net",
    "smtp_username": "relay-user@example.net",
    "smtp_password": SecretStr("synthetic-relay-key"),
    "mail_from": "no-reply@dwellground.example",
}


@pytest.fixture
def tmp_path():
    # Local mail folders must be ignored workspace subdirectories.
    relative = f".cache/smtp-test-{uuid.uuid4().hex}"
    folder = BACKEND_DIRECTORY.parent / relative
    folder.mkdir(parents=True)
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def settings(folder, **values):
    relative = folder.relative_to(BACKEND_DIRECTORY.parent).as_posix()
    return Settings(
        **{
            "environment": "development",
            "local_mailbox": f"{relative}/mail",
            **RELAY,
            **values,
        }
    )


class Relay:
    sent: list
    calls: list
    fail: Exception | None = None

    def __init__(self, host, port, timeout=None, context=None):
        Relay.calls.append(("connect", host, port, timeout, context is not None))

    def __enter__(self):
        return self

    def __exit__(self, *problem):
        return False

    def starttls(self, context=None):
        Relay.calls.append(("starttls", context is not None))

    def login(self, username, password):
        Relay.calls.append(("login", username, password))
        if Relay.fail:
            raise Relay.fail

    def send_message(self, message):
        Relay.sent.append(message)


@pytest.fixture
def relay(monkeypatch):
    Relay.sent, Relay.calls, Relay.fail = [], [], None
    monkeypatch.setattr(smtp_mail.smtplib, "SMTP", Relay)
    monkeypatch.setattr(smtp_mail.smtplib, "SMTP_SSL", Relay)
    return Relay


async def test_real_addresses_get_a_plain_email_over_starttls(tmp_path, relay):
    mailbox = smtp_mail.mailbox_for(settings(tmp_path))
    assert isinstance(mailbox, smtp_mail.SmtpMailbox)
    await mailbox.deliver("person@gmail.com", "verify_email", "secret-token-1")
    assert relay.calls[0][:3] == ("connect", "smtp-relay.example.net", 587)
    assert relay.calls[1] == ("starttls", True)
    assert relay.calls[2] == ("login", "relay-user@example.net", "synthetic-relay-key")
    (message,) = relay.sent
    assert message["To"] == "person@gmail.com"
    assert message["From"] == "DWELLGROUND <no-reply@dwellground.example>"
    assert message["Subject"] == "Confirm your email for DWELLGROUND"
    assert "secret-token-1" not in message["Subject"]
    body = message.get_content()
    assert "/verify-email#token=secret-token-1" in body and "NGU Top Products and Services" in body
    assert not message.is_multipart()


async def test_port_2525_uses_starttls_for_hosts_that_block_587(tmp_path, relay):
    mailbox = smtp_mail.mailbox_for(settings(tmp_path, smtp_port=2525))
    await mailbox.deliver("person@gmail.com", "reset_password", "secret-token-4")
    assert relay.calls[0][2] == 2525 and relay.calls[1] == ("starttls", True)


async def test_port_465_uses_tls_from_the_start(tmp_path, relay):
    mailbox = smtp_mail.mailbox_for(settings(tmp_path, smtp_port=465))
    await mailbox.deliver_notice("person@gmail.com", "A viewing was confirmed.", "/account")
    assert relay.calls[0][2] == 465 and relay.calls[0][4] is True
    assert not any(call[0] == "starttls" for call in relay.calls)
    assert relay.sent[0].get_content().startswith("A viewing was confirmed.")


async def test_made_up_testers_stay_in_the_local_sink(tmp_path, relay):
    mailbox = smtp_mail.mailbox_for(settings(tmp_path))
    await mailbox.deliver("tester-01@example.org", "reset_password", "secret-token-2")
    assert relay.calls == [] and relay.sent == []
    (written,) = (tmp_path / "mail").iterdir()
    assert json.loads(written.read_text())["recipient"] == "tester-01@example.org"


async def test_relay_failures_carry_no_relay_text(tmp_path, relay):
    relay.fail = smtplib.SMTPRecipientsRefused({"person@gmail.com": (550, b"no such user")})
    mailbox = smtp_mail.mailbox_for(settings(tmp_path))
    with pytest.raises(smtp_mail.MailUnavailable) as caught:
        await mailbox.deliver("person@gmail.com", "verify_email", "secret-token-3")
    assert "person@gmail.com" not in str(caught.value) and caught.value.__cause__ is None
    assert isinstance(caught.value, OSError)  # the app answers 503 for OSError


def test_without_a_relay_the_test_sink_is_used(tmp_path):
    relative = tmp_path.relative_to(BACKEND_DIRECTORY.parent).as_posix()
    plain = Settings(environment="development", local_mailbox=f"{relative}/mail")
    assert not plain.smtp_enabled
    assert isinstance(smtp_mail.mailbox_for(plain), LocalMailbox)


@pytest.mark.parametrize(
    "values, problem",
    [
        ({"smtp_password": None}, "together"),
        ({"smtp_port": 25}, "587"),
        ({"smtp_host": "relay.example.net:25"}, "plain host"),
        ({"mail_from": "DWELLGROUND <x@y.com>"}, "plain email"),
        ({"environment": "test"}, "never send"),
    ],
)
def test_relay_settings_fail_closed(tmp_path, values, problem):
    with pytest.raises(ValidationError, match=problem):
        settings(tmp_path, **values)
