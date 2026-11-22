from typing import Literal

from pydantic import BaseModel, SecretStr, field_validator

from app.schemas.auth import Credentials, EmptyInput


class RetentionItem(BaseModel):
    category: str
    label: str
    period: str
    outcome: str


class RetentionSchedule(BaseModel):
    status: Literal["proposed"]
    items: list[RetentionItem]


class ExportInput(EmptyInput):
    # None: use a fresh Google confirmation instead (SRS-A-002).
    password: SecretStr | None = None

    @field_validator("password")
    @classmethod
    def bounded_password(cls, value: SecretStr | None) -> SecretStr | None:
        return None if value is None else Credentials.bounded_password(value)


class ReopenInput(Credentials):
    pass
