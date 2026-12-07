"""24-hour forecasting and peak demand risk endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from backend.dependencies import ServiceDep, require_api_auth
from backend.schemas import CreateForecastRequest, ForecastResponse
from gridsmart.optimization.peak_schemas import PeakAnalysisResult

router = APIRouter(
    prefix="/api/v1/forecasts",
    tags=["Forecasts & Peak Detection"],
    dependencies=[Depends(require_api_auth)],
)


@router.post(
    "",
    response_model=ForecastResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate and persist a 24-hour community demand forecast",
)
def create_forecast(
    req: CreateForecastRequest,
    response: Response,
    service: ServiceDep,
) -> ForecastResponse:
    """Run approved Module 08 forecasting model strictly from < forecast_origin history."""
    fc, created = service.create_forecast(req)
    if not created:
        response.status_code = status.HTTP_200_OK
    return fc


@router.get(
    "/{run_id}",
    response_model=ForecastResponse,
    summary="Retrieve a persisted 24-hour forecast run",
)
def get_forecast(run_id: str, service: ServiceDep) -> ForecastResponse:
    """Return persisted forecast metadata and 24 hourly points."""
    return service.get_forecast(run_id)


@router.get(
    "/{run_id}/peaks",
    response_model=PeakAnalysisResult,
    summary="Detect peak demand, load factor, and risk periods for a forecast run",
)
def get_forecast_peaks(
    run_id: str,
    service: ServiceDep,
    capacity_kw: Annotated[float | None, Query(gt=0.0)] = None,
) -> PeakAnalysisResult:
    """Analyze a persisted 24-hour forecast for peaks, utilization, and warnings."""
    return service.get_forecast_peaks(run_id, capacity_override_kw=capacity_kw)
