"""Health and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from backend.dependencies import ServiceDep
from backend.schemas import HealthResponse, ReadyResponse

router = APIRouter(tags=["System"])


@router.get("/health", response_model=HealthResponse, summary="Liveness health probe")
def health(service: ServiceDep) -> HealthResponse:
    """Return service liveness status."""
    return HealthResponse(
        status="ok",
        service="gridsmart-api",
        version=service.settings.server.version,
    )


@router.get(
    "/ready",
    response_model=ReadyResponse,
    summary="Readiness probe checking DB, forecasting model, and HiGHS solver",
)
def ready(response: Response, service: ServiceDep) -> ReadyResponse:
    """Check DB connectivity, approved Module 08 model availability, and MILP solver."""
    is_ready, payload = service.check_readiness()
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return payload
