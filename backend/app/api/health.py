"""Liveness and database readiness health check endpoints."""

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.database import check_database_health

router = APIRouter(prefix="/health", tags=["Health"])


class LivenessResponse(BaseModel):
    status: str
    service: str
    environment: str


class ReadinessChecks(BaseModel):
    database: str


class ReadinessResponse(BaseModel):
    status: str
    service: str
    environment: str
    checks: ReadinessChecks


@router.get("/live", response_model=LivenessResponse, status_code=status.HTTP_200_OK)
async def liveness(request: Request) -> LivenessResponse:
    """Confirm the API process is running."""
    settings = request.app.state.settings
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ReadinessResponse,
            "description": "One or more required dependencies are unavailable.",
        }
    },
)
async def readiness(request: Request) -> ReadinessResponse | JSONResponse:
    """Confirm PostgreSQL connectivity before serving traffic."""
    settings = request.app.state.settings
    engine = request.app.state.db_engine
    db_ok, _ = await check_database_health(engine)

    payload = ReadinessResponse(
        status="ready" if db_ok else "not_ready",
        service=settings.app_name,
        environment=settings.app_env,
        checks=ReadinessChecks(database="ok" if db_ok else "unavailable"),
    )

    if not db_ok:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )
    return payload
