"""Foundation-only endpoints: process health and PostgreSQL readiness."""

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.core.database import probe_database
from app.schemas.health import LivenessResponse, ReadinessResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=LivenessResponse)
async def liveness(response: Response) -> LivenessResponse:
    response.headers["Cache-Control"] = "no-store"
    return LivenessResponse()


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse, "description": "Not ready"}},
)
async def readiness(request: Request) -> JSONResponse:
    checks = await probe_database(
        request.app.state.database_engine,
        request.app.state.migration_heads,
        request.app.state.settings.database_timeout_seconds,
    )
    ready = checks.database == "ok" and checks.migrations == "current"
    result = ReadinessResponse(status="ready" if ready else "not_ready", checks=checks)
    return JSONResponse(
        status_code=200 if ready else 503,
        content=result.model_dump(),
        headers={"Cache-Control": "no-store"},
    )
