"""Strict account inputs and public own-profile responses."""

import uuid

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.core.common_passwords import common_password

ORDINARY_PASSWORD_MINIMUM = 8
STAFF_PASSWORD_MINIMUM = 15


class EmailInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        try:
            return validate_email(value.strip(), check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            raise ValueError("Enter a valid email address.") from None


class Credentials(EmailInput):
    password: SecretStr

    @field_validator("password")
    @classmethod
    def bounded_password(cls, value: SecretStr) -> SecretStr:
        if not 1 <= len(value.get_secret_value()) <= 128:
            raise ValueError("Password must contain between 1 and 128 characters.")
        return value


class RegistrationInput(Credentials):
    full_name: str = Field(min_length=2, max_length=100)

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2 or any(ord(character) < 32 for character in cleaned):
            raise ValueError(
                "Enter a name between 2 and 100 characters without control characters."
            )
        return cleaned

    @field_validator("password")
    @classmethod
    def registration_password(cls, value: SecretStr) -> SecretStr:
        # Decision 198: ordinary accounts need 8 characters and a password that is not
        # among the 20,000 most common ones. Staff keep 15 (see staff_password).
        password = value.get_secret_value()
        if len(password) < ORDINARY_PASSWORD_MINIMUM:
            raise ValueError(f"Use a password of at least {ORDINARY_PASSWORD_MINIMUM} characters.")
        if common_password(password):
            raise ValueError("This password is too common. Choose a less predictable one.")
        return value

    @staticmethod
    def staff_password(value: SecretStr) -> SecretStr:
        """Staff can see private data, so they keep the longer minimum."""
        if len(value.get_secret_value()) < STAFF_PASSWORD_MINIMUM:
            raise ValueError(f"Staff passwords need at least {STAFF_PASSWORD_MINIMUM} characters.")
        return RegistrationInput.registration_password(value)


class LoginInput(Credentials):
    remember_me: bool = Field(default=False, strict=True)
    mfa_code: SecretStr | None = None

    @field_validator("mfa_code")
    @classmethod
    def valid_mfa_code(cls, value: SecretStr | None) -> SecretStr | None:
        from app.core.mfa_security import MFA_CODE_PATTERN

        if value is not None and not MFA_CODE_PATTERN.fullmatch(value.get_secret_value()):
            raise ValueError("Enter a six-digit authenticator code or a 32-character backup code.")
        return value


class CurrentUser(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    roles: list[str]
    email_verified: bool
    phone_verified: bool


class MessageResponse(BaseModel):
    message: str


class CsrfResponse(BaseModel):
    csrf_token: str


class EmptyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class ChallengeInput(EmptyInput):
    token: SecretStr

    @field_validator("token")
    @classmethod
    def valid_token(cls, value: SecretStr) -> SecretStr:
        from app.core.auth_security import TOKEN_PATTERN

        if not TOKEN_PATTERN.fullmatch(value.get_secret_value()):
            raise ValueError("This link is invalid. Request a new one.")
        return value


class ResetPasswordInput(ChallengeInput):
    password: SecretStr

    @field_validator("password")
    @classmethod
    def reset_password(cls, value: SecretStr) -> SecretStr:
        return RegistrationInput.registration_password(Credentials.bounded_password(value))
