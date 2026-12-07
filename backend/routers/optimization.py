"""MILP peak load optimization run and schedule retrieval endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from backend.dependencies import ServiceDep, require_api_auth
from backend.schemas import (
    CreateOptimizationRunRequest,
    OptimizationResult,
    OptimizationScheduleViewResponse,
)

router = APIRouter(
    prefix="/api/v1/optimization-runs",
    tags=["MILP Optimization"],
    dependencies=[Depends(require_api_auth)],
)


@router.post(
    "",
    response_model=OptimizationResult,
    status_code=status.HTTP_201_CREATED,
    summary="Execute bounded MILP peak-load optimization on a forecast run",
)
def create_optimization_run(
    req: CreateOptimizationRunRequest,
    service: ServiceDep,
) -> OptimizationResult:
    """Solve PuLP+HiGHS MILP scheduling under simulated fleet or registered devices."""
    return service.create_optimization_run(req)


@router.get(
    "/{optimization_id}",
    response_model=OptimizationResult,
    summary="Retrieve full MILP optimization run diagnostics and outputs",
)
def get_optimization_run(optimization_id: str, service: ServiceDep) -> OptimizationResult:
    """Return full OptimizationResult payload."""
    return service.get_optimization_run(optimization_id)


@router.get(
    "/{optimization_id}/schedule",
    response_model=OptimizationScheduleViewResponse,
    summary="Retrieve before/after load curves and device schedules for a run",
)
def get_optimization_schedule(
    optimization_id: str, service: ServiceDep
) -> OptimizationScheduleViewResponse:
    """Return hourly demand curve comparison and binary device schedule shifts."""
    return service.get_optimization_schedule(optimization_id)
