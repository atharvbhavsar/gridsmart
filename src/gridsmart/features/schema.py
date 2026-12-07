"""Reusable feature schema and data dictionary definitions for GridSmart."""

from __future__ import annotations

from pydantic import BaseModel, Field

from gridsmart.features.config import FeatureSettings


class FeatureSpec(BaseModel):
    """Metadata describing a single engineered feature."""

    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    dtype: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    description: str = Field(min_length=1)
    lookback_hours: int = Field(ge=0)


class TrainingScalerStat(BaseModel):
    """Training-only descriptive scaling statistics for a numeric feature."""

    mean: float
    std: float
    min: float
    max: float


class SplitBoundaryInfo(BaseModel):
    """Chronological boundary and row count metadata for a dataset split."""

    split_name: str
    row_count: int
    complete_24h_windows: int
    is_multiple_of_24h: bool
    start_timestamp: str
    end_timestamp: str
    held_out_for_final_evaluation_only: bool = False
    target_mean_kw: float
    target_std_kw: float
    target_min_kw: float
    target_max_kw: float


class FeatureSchema(BaseModel):
    """Versioned schema and data dictionary shared by training and inference."""

    schema_version: str = "1.0"
    dataset_id: str
    feature_version: str
    timestamp_column: str
    target_column: str
    target_unit: str
    max_lookback_hours: int
    feature_names: list[str]
    features: list[FeatureSpec]
    training_feature_stats: dict[str, TrainingScalerStat] = Field(default_factory=dict)


def build_feature_specs(settings: FeatureSettings) -> list[FeatureSpec]:
    """Build the ordered list of FeatureSpec definitions from settings."""
    specs: list[FeatureSpec] = [
        FeatureSpec(
            name="hour_of_day",
            category="calendar",
            dtype="int32",
            unit="hour (0-23)",
            description="Hour of day extracted from interval start timestamp (Europe/Lisbon).",
            lookback_hours=0,
        ),
        FeatureSpec(
            name="day_of_week",
            category="calendar",
            dtype="int32",
            unit="day_index (0=Mon..6=Sun)",
            description="ISO day of week index (0=Monday through 6=Sunday).",
            lookback_hours=0,
        ),
        FeatureSpec(
            name="month",
            category="calendar",
            dtype="int32",
            unit="month (1-12)",
            description="Calendar month of year (1=January through 12=December).",
            lookback_hours=0,
        ),
        FeatureSpec(
            name="is_weekend",
            category="calendar",
            dtype="int32",
            unit="binary (0/1)",
            description="Indicator equal to 1 for Saturday/Sunday and 0 for weekdays.",
            lookback_hours=0,
        ),
    ]

    if settings.features.include_cyclical:
        specs.extend(
            [
                FeatureSpec(
                    name="hour_sin",
                    category="cyclical",
                    dtype="float64",
                    unit="dimensionless [-1, 1]",
                    description="Sine encoding of 24-hour daily cycle: sin(2*pi*hour_of_day/24).",
                    lookback_hours=0,
                ),
                FeatureSpec(
                    name="hour_cos",
                    category="cyclical",
                    dtype="float64",
                    unit="dimensionless [-1, 1]",
                    description="Cosine encoding of 24-hour daily cycle: cos(2*pi*hour_of_day/24).",
                    lookback_hours=0,
                ),
                FeatureSpec(
                    name="dow_sin",
                    category="cyclical",
                    dtype="float64",
                    unit="dimensionless [-1, 1]",
                    description="Sine encoding of 7-day weekly cycle: sin(2*pi*day_of_week/7).",
                    lookback_hours=0,
                ),
                FeatureSpec(
                    name="dow_cos",
                    category="cyclical",
                    dtype="float64",
                    unit="dimensionless [-1, 1]",
                    description="Cosine encoding of 7-day weekly cycle: cos(2*pi*day_of_week/7).",
                    lookback_hours=0,
                ),
            ]
        )

    for lag in sorted(settings.features.lag_hours):
        specs.append(
            FeatureSpec(
                name=f"lag_{lag}h",
                category="lag",
                dtype="float64",
                unit="kW",
                description=f"Community hourly average power at exact timestamp t - {lag} hour(s).",
                lookback_hours=lag,
            )
        )

    for win in sorted(settings.features.rolling_windows_hours):
        specs.extend(
            [
                FeatureSpec(
                    name=f"rolling_mean_{win}h",
                    category="rolling",
                    dtype="float64",
                    unit="kW",
                    description=(
                        f"Shifted rolling mean of hourly avg_power_kw over t-{win}h .. t-1h "
                        "(excludes current target)."
                    ),
                    lookback_hours=win,
                ),
                FeatureSpec(
                    name=f"rolling_std_{win}h",
                    category="rolling",
                    dtype="float64",
                    unit="kW",
                    description=(
                        f"Shifted rolling sample std of hourly avg_power_kw over t-{win}h .. t-1h."
                    ),
                    lookback_hours=win,
                ),
                FeatureSpec(
                    name=f"rolling_min_{win}h",
                    category="rolling",
                    dtype="float64",
                    unit="kW",
                    description=(
                        f"Shifted rolling minimum of hourly avg_power_kw over t-{win}h .. t-1h."
                    ),
                    lookback_hours=win,
                ),
                FeatureSpec(
                    name=f"rolling_max_{win}h",
                    category="rolling",
                    dtype="float64",
                    unit="kW",
                    description=(
                        f"Shifted rolling maximum of hourly avg_power_kw over t-{win}h .. t-1h."
                    ),
                    lookback_hours=win,
                ),
            ]
        )

    if settings.features.include_quality_lags:
        specs.extend(
            [
                FeatureSpec(
                    name="lag_1h_is_complete_hour",
                    category="quality",
                    dtype="int32",
                    unit="binary (0/1)",
                    description="Whether hour t-1h had all 4 expected 15-min intervals.",
                    lookback_hours=1,
                ),
                FeatureSpec(
                    name="lag_1h_completeness_ratio",
                    category="quality",
                    dtype="float64",
                    unit="ratio (0-1]",
                    description="Observed-to-expected 15-min interval ratio at hour t-1h.",
                    lookback_hours=1,
                ),
                FeatureSpec(
                    name="lag_1h_imputed_cell_count",
                    category="quality",
                    dtype="int32",
                    unit="count",
                    description="Number of causally imputed customer cells during hour t-1h.",
                    lookback_hours=1,
                ),
                FeatureSpec(
                    name="lag_1h_dst_adjusted_intervals",
                    category="quality",
                    dtype="int32",
                    unit="count",
                    description="Number of DST-adjusted 15-min intervals during hour t-1h.",
                    lookback_hours=1,
                ),
                FeatureSpec(
                    name="rolling_24h_imputed_cells",
                    category="quality",
                    dtype="float64",
                    unit="count",
                    description="Sum of imputed_cell_count across t-24h .. t-1h.",
                    lookback_hours=24,
                ),
                FeatureSpec(
                    name="rolling_24h_complete_hours",
                    category="quality",
                    dtype="float64",
                    unit="count",
                    description="Count of complete hours across t-24h .. t-1h.",
                    lookback_hours=24,
                ),
            ]
        )

    return specs
