"""Public health responses intentionally omit operational secrets."""

from typing import Literal

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: Literal["dwellground-api"] = "dwellground-api"


class ReadinessChecks(BaseModel):
    database: Literal["ok", "unavailable", "not_configured"]
    migrations: Literal["current", "pending", "unknown"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks
