"""Pydantic request and response schemas for the 24-hour forecasting engine."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HistoricalHourlyPoint(BaseModel):
    """Single historical hourly community electricity demand input observation."""

    timestamp_start: datetime
    avg_power_kw: float = Field(ge=0.0)
    is_complete_hour: int = Field(default=1, ge=0, le=1)
    completeness_ratio: float = Field(default=1.0, gt=0.0, le=1.0)
    imputed_cell_count: int = Field(default=0, ge=0)
    dst_adjusted_intervals: int = Field(default=0, ge=0)


class ForecastRequest(BaseModel):
    """Input payload requesting a deterministic 24-hour community demand forecast."""

    forecast_origin: datetime
    historical_readings: list[HistoricalHourlyPoint] = Field(min_length=1)
    execution_mode: Literal["historical_replay", "scheduled_forecast"] = "historical_replay"
    dataset_id: str = Field(default="uci_eld_2012_2014_community_v1", min_length=1)
    horizon_hours: int = Field(default=24, ge=24, le=24)


class ForecastPoint(BaseModel):
    """Single predicted hour inside a 24-hour forecast response."""

    horizon_step: int = Field(ge=1, le=24)
    timestamp_start: datetime
    predicted_kw: float = Field(ge=0.0)
    predicted_kwh: float = Field(ge=0.0)
    lower_bound_kw: float | None = None
    upper_bound_kw: float | None = None


class ForecastResponse(BaseModel):
    """Complete, traceable 24-hour forecasting engine response."""

    run_id: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    model_family: str = Field(min_length=1)
    forecast_strategy: str = Field(min_length=1)
    feature_version: str = Field(min_length=1)
    execution_mode: Literal["historical_replay", "scheduled_forecast"]
    forecast_origin: datetime
    horizon_hours: int = Field(default=24, ge=24, le=24)
    history_start: datetime
    history_end: datetime
    history_rows_used: int = Field(ge=168)
    uncertainty_method: str
    summary_peak_kw: float = Field(ge=0.0)
    summary_total_kwh: float = Field(ge=0.0)
    predictions: list[ForecastPoint] = Field(min_length=24, max_length=24)
