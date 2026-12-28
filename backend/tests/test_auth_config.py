import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.auth import RegistrationInput


@pytest.mark.parametrize(
    "origins",
    [
        [],
        ["*"],
        ["http://evil.invalid"],
        ["http://127.0.0.1:3000/path"],
        ["https://user:password@example.com"],
    ],
)
def test_cookie_configuration_rejects_unsafe_origins(origins):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, auth_allowed_origins=origins)


def test_secure_cookies_require_https_origins():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, auth_cookie_secure=True)


def test_password_validation_does_not_echo_input():
    with pytest.raises(ValidationError) as failure:
        RegistrationInput(
            full_name="Synthetic Person", email="person@example.com", password="hidmark"
        )
    assert "hidmark" not in str(failure.value)


def test_reset_message_says_emailed_only_when_real_email_is_on():
    from types import SimpleNamespace

    from app.api.recovery import request_message

    assert "we have emailed a link" in request_message(SimpleNamespace(smtp_enabled=True))
    assert "local test mailbox" in request_message(SimpleNamespace(smtp_enabled=False))
