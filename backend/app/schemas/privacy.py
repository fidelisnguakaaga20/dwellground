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
    password: SecretStr

    @field_validator("password")
    @classmethod
    def bounded_password(cls, value: SecretStr) -> SecretStr:
        return Credentials.bounded_password(value)


class ReopenInput(Credentials):
    pass
