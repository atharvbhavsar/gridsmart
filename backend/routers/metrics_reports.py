"""Evaluation metrics and safe allowlisted report endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from backend.dependencies import ServiceDep, require_api_auth
from backend.schemas import (
    ForecastingMetricsResponse,
    OptimizationMetricsResponse,
    ReportContentResponse,
    TestPredictionsResponse,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["Metrics & Reports"],
    dependencies=[Depends(require_api_auth)],
)


@router.get(
    "/metrics/forecasting",
    response_model=ForecastingMetricsResponse,
    summary="Retrieve observed validation and held-out test forecasting metrics",
)
def get_forecasting_metrics(service: ServiceDep) -> ForecastingMetricsResponse:
    """Read real evaluation metrics directly from Modules 07 and 08 report artifacts."""
    return service.get_forecasting_metrics()


@router.get(
    "/metrics/test-predictions",
    response_model=TestPredictionsResponse,
    summary="Retrieve held-out test actual vs predicted demand series and error breakdowns",
)
def get_test_predictions(
    service: ServiceDep,
    window: Literal["1d", "7d", "30d", "all"] = Query(default="7d"),
) -> TestPredictionsResponse:
    """Serve actual vs predicted held-out test points, daily errors, and residual distribution."""
    return service.get_test_predictions(window=window)


@router.get(
    "/metrics/optimization",
    response_model=OptimizationMetricsResponse,
    summary="Retrieve empirical optimization evaluation summary and DB run count",
)
def get_optimization_metrics(service: ServiceDep) -> OptimizationMetricsResponse:
    """Read real Module 13 evaluation tables plus live DB optimization run count."""
    return service.get_optimization_metrics()


@router.get(
    "/reports/{report_id}",
    response_model=ReportContentResponse,
    summary="Retrieve an allowlisted evaluation report or persisted run artifact",
)
def get_report(report_id: str, service: ServiceDep) -> ReportContentResponse:
    """Serve allowlisted Markdown/JSON evaluation artifacts safely by ID."""
    return service.get_report(report_id)
