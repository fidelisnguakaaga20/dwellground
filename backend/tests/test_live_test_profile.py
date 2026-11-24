"""F30: the live-test settings profile fails closed (decision 165)."""

from types import SimpleNamespace

import pytest
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from starlette.requests import Request

from app.core.config import Settings
from app.main import create_app
from app.services.auth import source_address

ORIGIN = "https://tester.example.org"
PASSWORD = "synthetic-unused-password"
DATABASE = f"postgresql+asyncpg://dwellground_app:{PASSWORD}@127.0.0.1:15432/dwellground_live_test"
OTP_KEY = "A" * 43
MFA_KEY = Fernet.generate_key().decode("ascii")


def live(**overrides):
    values = {
        "_env_file": None,
        "environment": "live_test",
        "auth_cookie_secure": True,
        "auth_allowed_origins": [ORIGIN],
        "auth_link_origin": ORIGIN,
        "database_url": DATABASE,
        "phone_otp_key": OTP_KEY,
        "mfa_encryption_key": MFA_KEY,
        "self_registration": False,
        "api_docs": False,
        "client_address_header": "cf-connecting-ip",
    }
    values.update(overrides)
    return Settings(**values)


def test_a_complete_live_test_profile_starts_with_secure_cookies():
    settings = live()
    assert settings.session_cookie_name == "__Host-dwellground_session"
    assert live(client_address_header="none").environment == "live_test"


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"auth_cookie_secure": False}, "Secure"),
        ({"auth_allowed_origins": [ORIGIN, "https://127.0.0.1:3000"]}, "public HTTPS address only"),
        ({"auth_link_origin": "https://other.example.org"}, "link origin"),
        ({"database_url": None}, "DATABASE_URL"),
        (
            {"database_url": DATABASE.replace("127.0.0.1", "db.example.org")},
            "on this machine",
        ),
        ({"database_url": DATABASE.replace("live_test", "dev")}, "separate dwellground_live_test"),
        (
            {"database_url": DATABASE.replace("dwellground_app", "dwellground")},
            "application role",
        ),
        ({"phone_otp_key": None}, "PHONE_OTP_KEY"),
        ({"mfa_encryption_key": None}, "MFA_ENCRYPTION_KEY"),
        ({"self_registration": True}, "open sign-up needs real email"),
        ({"api_docs": True}, "API_DOCS=false"),
    ],
)
def test_each_missing_safeguard_refuses_to_start(overrides, problem):
    with pytest.raises(ValidationError) as failure:
        live(**overrides)
    message = str(failure.value)
    assert problem in message
    assert PASSWORD not in message and MFA_KEY not in message and OTP_KEY not in message


def test_open_sign_up_is_allowed_only_with_real_email():
    # Decision 197: people who sign up must be able to confirm their email.
    relay = {
        "smtp_host": "smtp-relay.example.net",
        "smtp_port": 2525,
        "smtp_username": "relay-user@example.net",
        "smtp_password": "synthetic-relay-key",
        "mail_from": "no-reply@example.org",
    }
    settings = live(self_registration=True, **relay)
    assert settings.self_registration and settings.smtp_enabled
    with pytest.raises(ValidationError, match="open sign-up needs real email"):
        live(self_registration=True)


def test_every_problem_is_listed_at_once():
    with pytest.raises(ValidationError) as failure:
        live(phone_otp_key=None, mfa_encryption_key=None, self_registration=True, api_docs=True)
    message = str(failure.value)
    for problem in ("PHONE_OTP_KEY", "MFA_ENCRYPTION_KEY", "SELF_REGISTRATION", "API_DOCS"):
        assert problem in message


def test_plain_http_or_loopback_origins_are_refused():
    with pytest.raises(ValidationError):
        live(auth_allowed_origins=["http://tester.example.org"], auth_link_origin=ORIGIN)
    with pytest.raises(ValidationError):
        live(
            auth_allowed_origins=["https://localhost:3000"],
            auth_link_origin="https://localhost:3000",
        )


def test_the_visitor_header_is_refused_in_development():
    with pytest.raises(ValidationError, match="live-test profile"):
        Settings(_env_file=None, client_address_header="cf-connecting-ip")


def request_from(peer, header_value=None, configured="cf-connecting-ip"):
    settings = SimpleNamespace(client_address_header=configured)
    headers = [] if header_value is None else [(b"cf-connecting-ip", header_value.encode())]
    scope = {
        "type": "http",
        "client": (peer, 50000),
        "headers": headers,
        "app": SimpleNamespace(state=SimpleNamespace(settings=settings)),
    }
    return Request(scope)


@pytest.mark.parametrize(
    ("peer", "value", "configured", "expected"),
    [
        ("127.0.0.1", "203.0.113.9", "cf-connecting-ip", "203.0.113.9"),
        ("::1", "2001:db8::0:1", "cf-connecting-ip", "2001:db8::1"),
        ("198.51.100.4", "203.0.113.9", "cf-connecting-ip", "198.51.100.4"),
        ("127.0.0.1", "not-an-address", "cf-connecting-ip", "127.0.0.1"),
        ("127.0.0.1", "203.0.113.9, 198.51.100.1", "cf-connecting-ip", "127.0.0.1"),
        ("127.0.0.1", None, "cf-connecting-ip", "127.0.0.1"),
        ("127.0.0.1", "203.0.113.9", "none", "127.0.0.1"),
    ],
)
def test_visitor_address_comes_from_the_tunnel_header_only_through_loopback(
    peer, value, configured, expected
):
    assert source_address(request_from(peer, value, configured)) == expected


async def call(settings, method, path, **kwargs):
    application = create_app(settings)
    async with LifespanManager(application):
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client:
            return await client.request(method, path, **kwargs)


def offline(**overrides):
    return Settings(
        _env_file=None,
        environment="test",
        database_url=None,
        test_database_url=None,
        auth_allowed_origins=["http://testserver"],
        **overrides,
    )


async def test_api_reference_pages_can_be_turned_off():
    for path in ("/api/v1/docs", "/api/v1/openapi.json"):
        assert (await call(offline(), "GET", path)).status_code == 200
        assert (await call(offline(api_docs=False), "GET", path)).status_code == 404


async def test_sign_up_is_by_invitation_when_self_registration_is_off():
    response = await call(
        offline(self_registration=False),
        "POST",
        "/api/v1/auth/register",
        json={
            "full_name": "Synthetic Person",
            "email": "person@example.com",
            "password": "a long synthetic passphrase",
        },
        headers={"origin": "http://testserver"},
    )
    assert response.status_code == 403
    assert "by invitation" in response.json()["detail"]
