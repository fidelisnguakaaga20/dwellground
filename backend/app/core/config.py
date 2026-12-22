"""Environment-backed settings without embedded credentials."""

import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

BACKEND_DIRECTORY = Path(__file__).resolve().parents[2]
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}
# The live-test profile (decision 165) runs on its own database, never the development one.
LIVE_TEST_DATABASE = "dwellground_live_test"
SCHEMA_OWNER = "dwellground"
# Names the only settings file a process reads instead of backend/.env, so live-test
# servers never fall back to development values (decision 168).
SETTINGS_FILE_VARIABLE = "DWELLGROUND_SETTINGS_FILE"


def chosen_settings_file(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or not path.is_file():
        raise RuntimeError(f"{SETTINGS_FILE_VARIABLE} must name an existing settings file.")
    return path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DWELLGROUND_",
        env_file=BACKEND_DIRECTORY / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    def __init__(self, **values):
        chosen = os.environ.get(SETTINGS_FILE_VARIABLE)
        if chosen and "_env_file" not in values:
            values["_env_file"] = chosen_settings_file(chosen)
        super().__init__(**values)

    environment: Literal["development", "test", "live_test"] = "development"
    database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None
    auth_test_database_url: SecretStr | None = None
    # The auth test database's least-privilege application role (decision 160).
    auth_test_app_database_url: SecretStr | None = None
    # Schema owner used only by migrations, when the service connects as a
    # least-privilege application role. It must name the same database.
    migration_database_url: SecretStr | None = None
    database_timeout_seconds: float = Field(default=3, ge=0.1, le=30)
    auth_cookie_secure: bool = False
    auth_allowed_origins: list[str] = [
        "http://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1:8100",
        "http://localhost:8100",
    ]
    auth_csrf_ip_limit: int = Field(default=60, ge=1, le=1000)
    auth_register_ip_limit: int = Field(default=10, ge=1, le=100)
    auth_login_ip_limit: int = Field(default=50, ge=1, le=1000)
    auth_login_account_limit: int = Field(default=10, ge=1, le=100)
    auth_challenge_ip_limit: int = Field(default=30, ge=1, le=1000)
    auth_challenge_account_limit: int = Field(default=5, ge=1, le=100)
    auth_challenge_consume_limit: int = Field(default=30, ge=1, le=1000)
    auth_link_origin: str = "http://127.0.0.1:3000"
    local_mailbox: str = ".local/mail"
    local_sms_mailbox: str = ".local/sms"
    phone_otp_key: SecretStr | None = None
    auth_phone_request_ip_limit: int = Field(default=30, ge=1, le=1000)
    auth_phone_request_account_limit: int = Field(default=5, ge=1, le=100)
    auth_phone_request_number_limit: int = Field(default=5, ge=1, le=100)
    auth_phone_confirm_ip_limit: int = Field(default=30, ge=1, le=1000)
    mfa_encryption_key: SecretStr | None = None
    # Only during a key change: the old key, still accepted for reading (decision 162).
    mfa_previous_encryption_key: SecretStr | None = None
    auth_mfa_enroll_ip_limit: int = Field(default=20, ge=1, le=1000)
    auth_mfa_enroll_account_limit: int = Field(default=5, ge=1, le=100)
    auth_mfa_confirm_ip_limit: int = Field(default=30, ge=1, le=1000)
    auth_closure_ip_limit: int = Field(default=30, ge=1, le=1000)
    auth_closure_account_limit: int = Field(default=5, ge=1, le=100)
    privacy_export_account_limit: int = Field(default=3, ge=1, le=100)
    auth_reopen_ip_limit: int = Field(default=30, ge=1, le=1000)
    auth_reopen_account_limit: int = Field(default=5, ge=1, le=100)
    auth_admin_mutation_limit: int = Field(default=60, ge=1, le=1000)
    landlord_enroll_account_limit: int = Field(default=5, ge=1, le=100)
    landlord_enroll_ip_limit: int = Field(default=30, ge=1, le=1000)
    property_write_limit: int = Field(default=60, ge=1, le=1000)
    property_record_limit: int = Field(default=100, ge=1, le=100)
    rental_availability_days: int = Field(default=7, ge=1, le=30)
    local_photo_quarantine: str = ".local/photo-quarantine"
    photo_upload_account_limit: int = Field(default=12, ge=1, le=100)
    photo_retained_bytes_limit: int = Field(default=240 * 1024 * 1024, ge=1, le=251658240)
    local_photo_derivatives: str = ".local/photo-derivatives"
    media_scanner: Literal["unconfigured", "clamav"] = "unconfigured"
    media_clamav_port: int = Field(default=3310, ge=1024, le=65535)
    media_scanner_timeout_seconds: int = Field(default=20, ge=1, le=30)
    evidence_synthetic_intake: bool = False
    evidence_synthetic_access: bool = False
    field_visits_synthetic: bool = False
    field_findings_synthetic: bool = False
    visit_photos_synthetic: bool = False
    visit_photo_synthetic_access: bool = False
    area_observations_synthetic: bool = False
    area_public_read_ip_limit: int = Field(default=120, ge=1, le=1000)
    listing_public_read_ip_limit: int = Field(default=300, ge=1, le=2000)
    # Seconds between background re-checks of changed public listings; 0 turns the
    # background task off (reads still re-check what they show; decision 177).
    public_index_refresh_seconds: float = Field(default=2.0, ge=0, le=60)
    saved_listing_write_limit: int = Field(default=60, ge=1, le=1000)
    enquiry_write_limit: int = Field(default=30, ge=1, le=1000)
    viewing_write_limit: int = Field(default=30, ge=1, le=1000)
    report_write_limit: int = Field(default=20, ge=1, le=1000)
    stay_demand_write_limit: int = Field(default=30, ge=1, le=1000)
    house_alert_write_limit: int = Field(default=30, ge=1, le=1000)
    notice_write_limit: int = Field(default=60, ge=1, le=1000)
    area_correction_limit: int = Field(default=10, ge=1, le=1000)
    local_evidence_quarantine: str = ".local/evidence-quarantine"
    local_evidence_derivatives: str = ".local/evidence-derivatives"
    evidence_upload_account_limit: int = Field(default=10, ge=1, le=100)
    evidence_retained_bytes_limit: int = Field(default=40 * 1024 * 1024, ge=1, le=41943040)
    # Live-test profile (F30, decision 165). Self sign-up and the API reference pages are
    # on locally and must be off in a live test; accounts are created by invitation.
    self_registration: bool = True
    api_docs: bool = True
    # Behind a Cloudflare tunnel every visitor reaches the API from this machine, so
    # throttles would treat all of them as one. This header is read only from loopback.
    client_address_header: Literal["none", "cf-connecting-ip"] = "none"
    # Google sign-in for ordinary accounts (SRS-A-002): off unless both are set.
    google_client_id: str | None = Field(default=None, max_length=200)
    google_client_secret: SecretStr | None = None
    google_authorization_endpoint: str = "https://accounts.google.com/o/oauth2/v2/auth"
    google_token_endpoint: str = "https://oauth2.googleapis.com/token"
    google_sign_in_limit: int = Field(default=20, ge=1, le=1000)
    # Real email through an SMTP relay (decision 196). Unset: the local test sink is used.
    smtp_host: str | None = Field(default=None, max_length=253)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, max_length=254)
    smtp_password: SecretStr | None = None
    mail_from: str | None = Field(default=None, max_length=254)
    # Real phone codes through Termii (decision 213). Unset: only made-up test numbers work.
    termii_api_key: SecretStr | None = None
    termii_sender: str | None = Field(default=None, max_length=11)
    termii_base_url: str = "https://v3.api.termii.com"

    @property
    def sms_enabled(self) -> bool:
        return self.termii_api_key is not None and self.termii_sender is not None

    @model_validator(mode="after")
    def validate_termii(self):
        if (self.termii_api_key is None) != (self.termii_sender is None):
            raise ValueError("Set both the Termii API key and sender, or neither.")
        if self.termii_sender is not None and not re.fullmatch(
            r"[A-Za-z0-9 -]{3,11}", self.termii_sender
        ):
            raise ValueError("The Termii sender is 3 to 11 letters or digits.")
        url = urlsplit(self.termii_base_url)
        local = self.environment == "test" and url.hostname in LOOPBACK_HOSTS
        if not local and (
            url.scheme != "https"
            or url.hostname is None
            or not (url.hostname == "termii.com" or url.hostname.endswith(".termii.com"))
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path not in {"", "/"}
        ):
            raise ValueError("The Termii address must be a plain https://….termii.com address.")
        return self

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id) and self.google_client_secret is not None

    @property
    def google_cookie_name(self) -> str:
        return "__Host-dwellground_google" if self.auth_cookie_secure else "dwellground_google"

    @model_validator(mode="after")
    def validate_google(self):
        if bool(self.google_client_id) != (self.google_client_secret is not None):
            raise ValueError("Set both the Google client ID and secret, or neither.")
        client = self.google_client_id
        if client and not re.fullmatch(r"[A-Za-z0-9._-]{1,200}", client):
            raise ValueError("The Google client ID has unexpected characters.")
        for endpoint in (self.google_authorization_endpoint, self.google_token_endpoint):
            url = urlsplit(endpoint)
            local = self.environment == "test" and url.hostname in LOOPBACK_HOSTS
            if url.scheme != "https" and not local:
                raise ValueError("Google endpoints must use HTTPS.")
            if url.username or url.password or url.query or url.fragment:
                raise ValueError("Google endpoints must be plain addresses.")
        return self

    @property
    def smtp_enabled(self) -> bool:
        return self.smtp_host is not None

    @model_validator(mode="after")
    def validate_smtp(self):
        values = (self.smtp_host, self.smtp_username, self.smtp_password, self.mail_from)
        if any(value is not None for value in values) and None in values:
            raise ValueError("Set the SMTP host, username, password and sender together.")
        if self.smtp_host is None:
            return self
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", self.smtp_host):
            raise ValueError("The SMTP host must be a plain host name.")
        # 2525 is the relay's STARTTLS port for hosts that block 587 (decision 196).
        if self.smtp_port not in {465, 587, 2525}:
            raise ValueError("Use SMTP port 587 or 2525 (STARTTLS) or 465 (TLS).")
        if not re.fullmatch(r"[^@\s<>\"]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", self.mail_from):
            raise ValueError("The sender must be a plain email address.")
        if self.environment == "test":
            raise ValueError("Tests never send real email.")
        return self

    @model_validator(mode="after")
    def synthetic_evidence_only(self):
        if self.visit_photo_synthetic_access and not (
            self.visit_photos_synthetic and self.evidence_synthetic_access
        ):
            raise ValueError(
                "Synthetic visit-photo viewing requires guarded photos and evidence access."
            )
        if self.visit_photos_synthetic and not (
            self.field_visits_synthetic and self.evidence_synthetic_intake
        ):
            raise ValueError("Synthetic visit photos require guarded visits and evidence intake.")
        if self.field_findings_synthetic and not (
            self.field_visits_synthetic and self.evidence_synthetic_access
        ):
            raise ValueError("Synthetic findings require guarded visits and evidence access.")
        if self.evidence_synthetic_access and not self.evidence_synthetic_intake:
            raise ValueError("Synthetic evidence access requires guarded synthetic intake.")
        if (
            self.evidence_synthetic_intake
            or self.field_visits_synthetic
            or self.area_observations_synthetic
        ):
            if self.environment != "test" or self.database_url is None:
                raise ValueError("Synthetic evidence intake requires the guarded test environment.")
            url = make_url(self.database_url.get_secret_value())
            if (url.host, url.port, url.database) != ("127.0.0.1", 15432, "dwellground_auth_test"):
                raise ValueError(
                    "Synthetic evidence intake requires the isolated auth test database."
                )
        return self

    @field_validator(
        "database_url",
        "test_database_url",
        "auth_test_database_url",
        "auth_test_app_database_url",
        "migration_database_url",
    )
    @classmethod
    def require_postgresql(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return value
        try:
            url = make_url(value.get_secret_value())
            valid = (
                url.drivername == "postgresql+asyncpg"
                and bool(url.host)
                and bool(url.database)
                and bool(url.username)
            )
        except Exception:
            valid = False
        if not valid:
            raise ValueError("Use a configured postgresql+asyncpg database URL.")
        return value

    @model_validator(mode="after")
    def validate_auth_origins(self):
        if not self.auth_allowed_origins:
            raise ValueError("At least one explicit authentication origin is required.")
        for origin in self.auth_allowed_origins:
            url = urlsplit(origin)
            if (
                url.scheme not in {"http", "https"}
                or not url.hostname
                or url.username
                or url.password
                or url.path
                or url.query
                or url.fragment
            ):
                raise ValueError("Authentication origins must be explicit HTTP(S) origins.")
            local = url.hostname in LOOPBACK_HOSTS
            test_origin = self.environment == "test" and url.hostname == "testserver"
            if not self.auth_cookie_secure and not (local or test_origin):
                raise ValueError("Non-Secure authentication cookies are allowed only on loopback.")
            if self.auth_cookie_secure and url.scheme != "https":
                raise ValueError("Secure authentication cookies require HTTPS origins.")
        return self

    @property
    def session_cookie_name(self) -> str:
        return "__Host-dwellground_session" if self.auth_cookie_secure else "dwellground_session"

    @model_validator(mode="after")
    def validate_local_delivery(self):
        # This batch implements only a local sink, never an SMTP/provider transport.
        origin = urlsplit(self.auth_link_origin)
        # A live test checks its HTTPS link origin in validate_live_test instead.
        if self.environment != "live_test" and (
            origin.scheme not in {"http", "https"}
            or origin.hostname not in {"localhost", "127.0.0.1", "::1"}
            or origin.username
            or origin.password
            or origin.path
            or origin.query
            or origin.fragment
        ):
            raise ValueError("Test email links require an explicit loopback HTTP(S) origin.")
        root = BACKEND_DIRECTORY.parent.resolve()
        for configured in (
            self.local_mailbox,
            self.local_sms_mailbox,
            self.local_photo_quarantine,
            self.local_photo_derivatives,
        ):
            directory = (root / configured).resolve()
            if not any(
                directory.is_relative_to(root / folder) and directory != root / folder
                for folder in (".local", ".cache")
            ):
                raise ValueError("Local files must stay in an ignored workspace subdirectory.")
        if (root / self.local_photo_derivatives).resolve() == (
            root / self.local_photo_quarantine
        ).resolve():
            raise ValueError(
                "Original quarantine and private derivatives need separate directories."
            )
        if self.phone_otp_key is not None:
            import re

            if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", self.phone_otp_key.get_secret_value()):
                raise ValueError(
                    "Phone OTP key must be a generated URL-safe secret of 43–128 characters."
                )
        if self.mfa_encryption_key is not None:
            from cryptography.fernet import Fernet

            try:
                Fernet(self.mfa_encryption_key.get_secret_value().encode("ascii"))
            except ValueError, UnicodeError:
                raise ValueError("Use a separately generated Fernet MFA encryption key.") from None
        if self.mfa_previous_encryption_key is not None:
            from cryptography.fernet import Fernet

            previous = self.mfa_previous_encryption_key.get_secret_value()
            if self.mfa_encryption_key is None:
                raise ValueError("A previous MFA key needs a current MFA key.")
            if previous == self.mfa_encryption_key.get_secret_value():
                raise ValueError("The previous MFA key must differ from the current key.")
            try:
                Fernet(previous.encode("ascii"))
            except ValueError, UnicodeError:
                raise ValueError("Use a separately generated Fernet MFA encryption key.") from None
        return self

    @model_validator(mode="after")
    def validate_live_test(self):
        """Fail closed: a live test starts only when every safeguard is in place (decision 165).

        Lists every problem at once so they can all be fixed together. Never echoes values.
        """
        if self.client_address_header != "none" and self.environment == "development":
            raise ValueError("A trusted visitor-address header is only for the live-test profile.")
        if self.environment != "live_test":
            return self
        problems = []
        if not self.auth_cookie_secure:
            problems.append("set DWELLGROUND_AUTH_COOKIE_SECURE=true")
        if any(urlsplit(o).hostname in LOOPBACK_HOSTS for o in self.auth_allowed_origins):
            problems.append("allowed origins must be the public HTTPS address only")
        link = urlsplit(self.auth_link_origin)
        if (
            link.scheme != "https"
            or link.hostname in LOOPBACK_HOSTS
            or self.auth_link_origin not in self.auth_allowed_origins
        ):
            problems.append("the link origin must be the public HTTPS address")
        if self.database_url is None:
            problems.append("set DWELLGROUND_DATABASE_URL")
        else:
            url = make_url(self.database_url.get_secret_value())
            if url.host not in LOOPBACK_HOSTS:
                problems.append("the database must run on this machine")
            if url.database != LIVE_TEST_DATABASE:
                problems.append(f"use the separate {LIVE_TEST_DATABASE} database")
            if url.username == SCHEMA_OWNER:
                problems.append("connect as the application role, not the schema owner")
        if self.phone_otp_key is None:
            problems.append("set DWELLGROUND_PHONE_OTP_KEY")
        if self.mfa_encryption_key is None:
            problems.append("set DWELLGROUND_MFA_ENCRYPTION_KEY")
        # Open sign-up only with real email, so new people can confirm it (decision 197).
        if self.self_registration and not self.smtp_enabled:
            problems.append(
                "open sign-up needs real email: set the DWELLGROUND_SMTP_ settings, or "
                "DWELLGROUND_SELF_REGISTRATION=false (accounts by invitation)"
            )
        if self.api_docs:
            problems.append("set DWELLGROUND_API_DOCS=false")
        if problems:
            raise ValueError("The live-test profile refuses to start: " + "; ".join(problems) + ".")
        return self
