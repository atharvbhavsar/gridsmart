"""Pydantic output schemas and solver diagnostics for Module 12 MILP optimization."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from gridsmart.optimization.device_schemas import DeviceDemandProfile, DeviceType

OptimizationStatus = Literal["optimal", "feasible", "infeasible", "unbounded", "timeout", "error"]


class SolverDiagnostics(BaseModel):
    """Exact solver status, timing, MIP gap, and formulation dimensions."""

    solver_name: str
    status: OptimizationStatus
    raw_lp_status: int
    raw_lp_status_label: str
    raw_solution_status: int
    raw_solution_status_label: str
    solve_time_seconds: float = Field(ge=0.0)
    secondary_solve_time_seconds: float = Field(default=0.0, ge=0.0)
    secondary_applied: bool = False
    binary_variable_count: int = Field(ge=0)
    constraint_count: int = Field(ge=0)
    time_limit_seconds: float = Field(gt=0.0)
    hard_capacity_kw: float | None = None
    validation_passed: bool
    message: str


class DeviceScheduleComparison(BaseModel):
    """Comparison of original vs MILP-optimized binary schedule for a device."""

    device_id: str = Field(min_length=1)
    device_type: DeviceType
    enabled: bool
    interruptible: bool
    rated_power_kw: float = Field(gt=0.0)
    required_energy_kwh: float = Field(gt=0.0)
    original_schedule: list[int] = Field(min_length=24, max_length=24)
    optimized_schedule: list[int] = Field(min_length=24, max_length=24)
    original_start_step: int | None = None
    optimized_start_step: int | None = None
    start_shift_hours: int = 0
    delivered_energy_kwh: float = Field(ge=0.0)


class OptimizationResult(BaseModel):
    """Complete MILP peak load optimization output linked cleanly to scenario & forecast."""

    optimization_id: str = Field(min_length=1)
    scenario_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    scenario_level: str = Field(min_length=1)
    forecast_origin: datetime
    horizon_hours: int = Field(default=24, ge=24, le=24)
    timestamps: list[datetime] = Field(min_length=24, max_length=24)

    status: OptimizationStatus
    is_valid_schedule: bool
    diagnostics: SolverDiagnostics
    formulation_assumptions: str

    background_demand_kw: list[float] = Field(min_length=24, max_length=24)
    original_flexible_kw: list[float] = Field(min_length=24, max_length=24)
    original_total_kw: list[float] = Field(min_length=24, max_length=24)
    optimized_flexible_kw: list[float] = Field(default_factory=list)
    optimized_total_kw: list[float] = Field(default_factory=list)

    original_peak_kw: float = Field(ge=0.0)
    optimized_peak_kw: float | None = None
    peak_reduction_kw: float | None = None
    peak_reduction_pct: float | None = None
    background_total_kwh: float = Field(ge=0.0)
    original_total_kwh: float = Field(ge=0.0)
    optimized_total_kwh: float | None = None
    flexible_energy_preserved: bool

    device_comparisons: list[DeviceScheduleComparison] = Field(default_factory=list)
    optimized_device_profiles: list[DeviceDemandProfile] = Field(default_factory=list)
