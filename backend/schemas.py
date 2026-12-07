"""Pydantic API request/response contracts and structured error models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from gridsmart.forecasting.schemas import ForecastResponse, HistoricalHourlyPoint
from gridsmart.optimization.device_schemas import DeviceType, ScenarioLevel
from gridsmart.optimization.milp_schemas import DeviceScheduleComparison, OptimizationResult


class ErrorResponse(BaseModel):
    """Consistent structured API error payload."""

    request_id: str
    error_code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    """Liveness probe payload."""

    status: Literal["ok"]
    service: str
    version: str


class ReadyResponse(BaseModel):
    """Readiness probe verifying database, forecasting engine, and solver."""

    status: Literal["ready", "not_ready"]
    checks: dict[str, str]


class DatasetSummary(BaseModel):
    """Dataset metadata record."""

    dataset_id: str
    dataset_name: str
    source_name: str
    timezone: str
    timestamp_convention: str
    power_unit: str
    energy_unit: str
    resolution_minutes: int
    customer_count: int
    start_timestamp: datetime
    end_timestamp: datetime
    row_count: int
    is_simulated_community: bool


class DatasetListResponse(BaseModel):
    """Paginated datasets response."""

    total: int
    limit: int
    offset: int
    items: list[DatasetSummary]


class HistoryPoint(BaseModel):
    """Single hourly historical community electricity demand point."""

    dataset_id: str
    timestamp_start: datetime
    avg_power_kw: float
    energy_kwh: float
    peak_15min_kw: float
    min_15min_kw: float
    completeness_ratio: float
    is_complete_hour: bool
    is_simulated_aggregate: bool


class HistoryListResponse(BaseModel):
    """Paginated, time-filtered historical demand readings response."""

    dataset_id: str
    total: int
    limit: int
    offset: int
    items: list[HistoryPoint]


class CreateForecastRequest(BaseModel):
    """Request to run 24h forecasting engine using DB history or supplied readings."""

    forecast_origin: datetime
    dataset_id: str | None = None
    execution_mode: Literal["historical_replay", "scheduled_forecast"] = "historical_replay"
    historical_readings: list[HistoricalHourlyPoint] | None = Field(default=None, max_length=2000)
    force_recompute: bool = False


class DeviceCreateRequest(BaseModel):
    """Create a registered simulated flexible device."""

    device_id: str = Field(min_length=1, max_length=64)
    dataset_id: str | None = None
    device_type: DeviceType
    rated_power_kw: float = Field(gt=0.0, le=10_000_000.0)
    required_duration_hours: int = Field(ge=1, le=24)
    allowed_intervals: list[int] = Field(min_length=1, max_length=24)
    interruptible: bool = True
    is_overnight_window: bool = False
    original_schedule: list[int] = Field(min_length=24, max_length=24)
    enabled: bool = True


class DeviceUpdateRequest(BaseModel):
    """Partial update to an existing registered simulated flexible device."""

    device_type: DeviceType | None = None
    rated_power_kw: float | None = Field(default=None, gt=0.0, le=10_000_000.0)
    required_duration_hours: int | None = Field(default=None, ge=1, le=24)
    allowed_intervals: list[int] | None = Field(default=None, min_length=1, max_length=24)
    interruptible: bool | None = None
    is_overnight_window: bool | None = None
    original_schedule: list[int] | None = Field(default=None, min_length=24, max_length=24)
    enabled: bool | None = None


class DeviceResponse(BaseModel):
    """Registered flexible device response schema."""

    device_id: str
    dataset_id: str
    device_type: DeviceType
    rated_power_kw: float
    required_energy_kwh: float
    required_duration_hours: int
    earliest_step: int
    deadline_step: int
    allowed_intervals: list[int]
    interruptible: bool
    is_overnight_window: bool
    original_schedule: list[int]
    enabled: bool
    is_simulated: bool = True
    created_at_utc: datetime
    updated_at_utc: datetime


class DeviceListResponse(BaseModel):
    """Paginated device list response."""

    total: int
    limit: int
    offset: int
    items: list[DeviceResponse]


class CreateOptimizationRunRequest(BaseModel):
    """Request to run MILP peak optimization on a forecast run."""

    forecast_run_id: str = Field(min_length=1)
    scenario_level: ScenarioLevel = "medium"
    use_registered_devices: bool = False
    fleet_mode: Literal["reference", "community_fleets"] = "reference"
    target_flex_share_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    hard_capacity_kw: float | None = Field(default=None, gt=0.0)
    seed: int | None = None


class OptimizationScheduleViewResponse(BaseModel):
    """Structured hourly curve & device-schedule comparison for a run."""

    optimization_id: str
    scenario_id: str
    run_id: str
    status: str
    is_valid_schedule: bool
    forecast_origin: datetime
    timestamps: list[datetime]
    background_demand_kw: list[float]
    original_flexible_kw: list[float]
    original_total_kw: list[float]
    optimized_flexible_kw: list[float]
    optimized_total_kw: list[float]
    original_peak_kw: float
    optimized_peak_kw: float | None
    peak_reduction_kw: float | None
    peak_reduction_pct: float | None
    flexible_energy_preserved: bool
    device_comparisons: list[DeviceScheduleComparison]


class ForecastingMetricsResponse(BaseModel):
    """Aggregated real evaluation metrics from Modules 07 and 08 artifacts."""

    selected_model: dict[str, Any]
    validation_models: list[dict[str, Any]]
    held_out_test_comparison: list[dict[str, Any]]
    dataset_splits: dict[str, Any] = Field(default_factory=dict)
    training_metadata: dict[str, Any] = Field(default_factory=dict)
    training_history: dict[str, Any] = Field(default_factory=dict)
    error_analysis: dict[str, Any] = Field(default_factory=dict)


class TestPredictionsResponse(BaseModel):
    """Actual vs predicted held-out test demand series, daily errors, and residual bins."""

    model_name: str
    total_points: int
    window: Literal["1d", "7d", "30d", "all"]
    points: list[dict[str, Any]]
    daily_errors: list[dict[str, Any]]
    residual_histogram: list[dict[str, Any]]


class OptimizationMetricsResponse(BaseModel):
    """Aggregated real evaluation metrics from Module 13 + DB run counts."""

    total_db_optimization_runs: int
    summary_by_method_and_level: list[dict[str, Any]]
    summary_by_day: list[dict[str, Any]]


class ReportContentResponse(BaseModel):
    """Allowlisted report or persisted run artifact payload."""

    report_id: str
    title: str
    content_type: Literal["application/json", "text/markdown"]
    content: Any


__all__ = [
    "CreateForecastRequest",
    "CreateOptimizationRunRequest",
    "DatasetListResponse",
    "DatasetSummary",
    "DeviceCreateRequest",
    "DeviceListResponse",
    "DeviceResponse",
    "DeviceUpdateRequest",
    "ErrorResponse",
    "ForecastResponse",
    "ForecastingMetricsResponse",
    "HealthResponse",
    "HistoryListResponse",
    "HistoryPoint",
    "OptimizationMetricsResponse",
    "OptimizationResult",
    "OptimizationScheduleViewResponse",
    "ReadyResponse",
    "ReportContentResponse",
    "TestPredictionsResponse",
]
