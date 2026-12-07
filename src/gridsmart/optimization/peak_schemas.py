"""Pydantic schemas for Module 10 peak demand detection and risk classification."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

RiskLevel = Literal["normal", "high", "critical", "overload", "unknown_capacity"]
WarningSeverity = Literal["info", "warning", "high", "critical"]


class HourlyRiskAssessment(BaseModel):
    """Hourly demand level, utilization percentage, and classification."""

    horizon_step: int = Field(ge=1, le=24)
    timestamp_start: datetime
    predicted_kw: float = Field(ge=0.0)
    is_peak_hour: bool
    utilization_pct: float | None = None
    risk_level: RiskLevel
    is_capacity_exceedance: bool


class PeakPeriod(BaseModel):
    """Contiguous run of high-risk hours (utilization >= high threshold)."""

    period_id: int = Field(ge=1)
    start_timestamp: datetime
    last_hour_start: datetime
    duration_hours: int = Field(ge=1)
    horizon_steps: list[int] = Field(min_length=1)
    peak_kw: float = Field(ge=0.0)
    peak_timestamp: datetime
    mean_kw: float = Field(ge=0.0)
    max_utilization_pct: float = Field(ge=0.0)
    highest_risk_level: Literal["high", "critical", "overload"]


class CapacityExceedanceEvent(BaseModel):
    """Contiguous run of hours exceeding configured reference capacity (>100%)."""

    event_id: int = Field(ge=1)
    start_timestamp: datetime
    last_hour_start: datetime
    duration_hours: int = Field(ge=1)
    horizon_steps: list[int] = Field(min_length=1)
    max_predicted_kw: float = Field(ge=0.0)
    max_excess_kw: float = Field(gt=0.0)
    max_utilization_pct: float = Field(gt=100.0)
    total_excess_kwh: float = Field(gt=0.0)


class DemandWarning(BaseModel):
    """Machine-readable warning describing capacity status or threshold findings."""

    code: str = Field(min_length=1)
    severity: WarningSeverity
    is_simulated: bool
    affected_hours: list[int] = Field(default_factory=list)
    affected_timestamps: list[datetime] = Field(default_factory=list)
    threshold_pct: float | None = None
    message: str = Field(min_length=1)


class PeakAnalysisResult(BaseModel):
    """Complete traceable peak detection and risk report for a 24h forecast run."""

    analysis_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    forecast_strategy: str = Field(min_length=1)
    execution_mode: str = Field(min_length=1)
    forecast_origin: datetime
    horizon_hours: int = Field(ge=1)

    peak_kw: float = Field(ge=0.0)
    peak_timestamps: list[datetime] = Field(min_length=1)
    peak_horizon_steps: list[int] = Field(min_length=1)
    min_kw: float = Field(ge=0.0)
    min_timestamps: list[datetime] = Field(min_length=1)
    average_kw: float = Field(ge=0.0)
    total_kwh: float = Field(ge=0.0)
    load_factor: float | None = None
    load_factor_status: str

    configured_capacity_kw: float | None = None
    capacity_known: bool
    is_simulated_capacity: bool
    capacity_label: str
    capacity_disclaimer: str

    overall_risk_level: RiskLevel
    high_risk_hour_count: int = Field(ge=0)
    exceedance_hour_count: int = Field(ge=0)
    max_utilization_pct: float | None = None
    max_excess_kw: float | None = None

    hourly_assessments: list[HourlyRiskAssessment] = Field(min_length=1)
    peak_periods: list[PeakPeriod] = Field(default_factory=list)
    exceedance_events: list[CapacityExceedanceEvent] = Field(default_factory=list)
    warnings: list[DemandWarning] = Field(default_factory=list)
