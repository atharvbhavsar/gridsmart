"""SQLAlchemy ORM models for GridSmart PostgreSQL storage."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA_NAME = "gridsmart"


class Base(DeclarativeBase):
    """Declarative base with GridSmart schema metadata."""

    metadata = MetaData(schema=SCHEMA_NAME)


class DatasetRecord(Base):
    """Dataset-level provenance, units, timestamp conventions, and population hash."""

    __tablename__ = "datasets"
    __table_args__ = (
        CheckConstraint("power_unit = 'kW'", name="ck_datasets_power_unit"),
        CheckConstraint("energy_unit = 'kWh'", name="ck_datasets_energy_unit"),
        CheckConstraint("resolution_minutes > 0", name="ck_datasets_resolution"),
        CheckConstraint("customer_count > 0", name="ck_datasets_customer_count"),
        CheckConstraint("row_count >= 0", name="ck_datasets_row_count"),
        {"schema": SCHEMA_NAME},
    )

    dataset_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp_convention: Mapped[str] = mapped_column(String(128), nullable=False)
    power_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    energy_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    resolution_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    customer_count: Mapped[int] = mapped_column(Integer, nullable=False)
    customer_population_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    start_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    end_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    is_simulated_community: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    processed_file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CustomerRecord(Base):
    """Approved community customer metadata and activity summary."""

    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint(
            "completeness_pct >= 0.0 AND completeness_pct <= 100.0",
            name="ck_customers_completeness",
        ),
        CheckConstraint(
            "active_zero_pct >= 0.0 AND active_zero_pct <= 100.0",
            name="ck_customers_active_zero",
        ),
        CheckConstraint("mean_kw >= 0.0", name="ck_customers_mean_kw"),
        CheckConstraint("max_kw >= 0.0", name="ck_customers_max_kw"),
        Index("ix_customers_dataset_selected", "dataset_id", "selected_for_community"),
        {"schema": SCHEMA_NAME},
    )

    dataset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.datasets.dataset_id", ondelete="CASCADE"),
        primary_key=True,
    )
    customer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    selected_for_community: Mapped[bool] = mapped_column(Boolean, nullable=False)
    first_nonzero_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )
    last_nonzero_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )
    completeness_pct: Mapped[float] = mapped_column(Float, nullable=False)
    active_zero_pct: Mapped[float] = mapped_column(Float, nullable=False)
    mean_kw: Mapped[float] = mapped_column(Float, nullable=False)
    max_kw: Mapped[float] = mapped_column(Float, nullable=False)


class HourlyEnergyReading(Base):
    """Hourly aggregated community electricity demand (kW) and energy (kWh)."""

    __tablename__ = "hourly_energy_readings"
    __table_args__ = (
        CheckConstraint("avg_power_kw >= 0.0", name="ck_hourly_avg_power"),
        CheckConstraint("energy_kwh >= 0.0", name="ck_hourly_energy"),
        CheckConstraint("peak_15min_kw >= 0.0", name="ck_hourly_peak_15min"),
        CheckConstraint("min_15min_kw >= 0.0", name="ck_hourly_min_15min"),
        CheckConstraint("customer_count > 0", name="ck_hourly_customer_count"),
        CheckConstraint(
            "observed_intervals >= 1 AND observed_intervals <= 4",
            name="ck_hourly_observed_intervals",
        ),
        CheckConstraint("expected_intervals >= 1", name="ck_hourly_expected_intervals"),
        CheckConstraint(
            "completeness_ratio > 0.0 AND completeness_ratio <= 1.0",
            name="ck_hourly_completeness_ratio",
        ),
        CheckConstraint("imputed_interval_count >= 0", name="ck_hourly_imputed_intervals"),
        CheckConstraint("imputed_cell_count >= 0", name="ck_hourly_imputed_cells"),
        CheckConstraint("dst_adjusted_intervals >= 0", name="ck_hourly_dst_adjusted"),
        CheckConstraint("suspicious_spike_count >= 0", name="ck_hourly_spike_count"),
        Index("ix_hourly_timestamp_start", "timestamp_start"),
        Index("ix_hourly_dataset_complete", "dataset_id", "is_complete_hour"),
        {"schema": SCHEMA_NAME},
    )

    dataset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.datasets.dataset_id", ondelete="CASCADE"),
        primary_key=True,
    )
    timestamp_start: Mapped[datetime] = mapped_column(DateTime(timezone=False), primary_key=True)
    avg_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    peak_15min_kw: Mapped[float] = mapped_column(Float, nullable=False)
    min_15min_kw: Mapped[float] = mapped_column(Float, nullable=False)
    customer_count: Mapped[int] = mapped_column(Integer, nullable=False)
    observed_intervals: Mapped[int] = mapped_column(Integer, nullable=False)
    expected_intervals: Mapped[int] = mapped_column(Integer, nullable=False)
    completeness_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    is_complete_hour: Mapped[bool] = mapped_column(Boolean, nullable=False)
    imputed_interval_count: Mapped[int] = mapped_column(Integer, nullable=False)
    imputed_cell_count: Mapped[int] = mapped_column(Integer, nullable=False)
    dst_adjusted_intervals: Mapped[int] = mapped_column(Integer, nullable=False)
    suspicious_spike_count: Mapped[int] = mapped_column(Integer, nullable=False)
    is_simulated_aggregate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DataQualityRecord(Base):
    """Persisted data quality metrics from cleaning and transformation stages."""

    __tablename__ = "data_quality_records"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id",
            "stage",
            "metric_name",
            name="uq_quality_dataset_stage_metric",
        ),
        Index("ix_quality_dataset_stage", "dataset_id", "stage"),
        {"schema": SCHEMA_NAME},
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    dataset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.datasets.dataset_id", ondelete="CASCADE"),
        nullable=False,
    )
    stage: Mapped[str] = mapped_column(String(64), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(128), nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ForecastRunRecord(Base):
    """Persisted forecast execution metadata linking model version, strategy, and origin."""

    __tablename__ = "forecast_runs"
    __table_args__ = (
        CheckConstraint("horizon_hours = 24", name="ck_forecast_runs_horizon_24"),
        CheckConstraint("history_rows_used >= 168", name="ck_forecast_runs_history_rows"),
        CheckConstraint("total_predicted_kwh >= 0.0", name="ck_forecast_runs_total_kwh"),
        CheckConstraint("peak_predicted_kw >= 0.0", name="ck_forecast_runs_peak_kw"),
        CheckConstraint(
            "execution_mode IN ('historical_replay', 'scheduled_forecast')",
            name="ck_forecast_runs_exec_mode",
        ),
        Index("ix_forecast_runs_dataset_origin", "dataset_id", "forecast_origin"),
        {"schema": SCHEMA_NAME},
    )

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.datasets.dataset_id", ondelete="CASCADE"),
        nullable=False,
    )
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    model_family: Mapped[str] = mapped_column(String(64), nullable=False)
    forecast_strategy: Mapped[str] = mapped_column(String(64), nullable=False)
    feature_version: Mapped[str] = mapped_column(String(32), nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    forecast_origin: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    horizon_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    history_start: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    history_end: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    history_rows_used: Mapped[int] = mapped_column(Integer, nullable=False)
    total_predicted_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    peak_predicted_kw: Mapped[float] = mapped_column(Float, nullable=False)
    uncertainty_method: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ForecastPointRecord(Base):
    """Individual hourly forecast points (horizon steps 1..24) belonging to a forecast run."""

    __tablename__ = "forecast_points"
    __table_args__ = (
        CheckConstraint(
            "horizon_step >= 1 AND horizon_step <= 24",
            name="ck_forecast_points_horizon_step",
        ),
        CheckConstraint("predicted_kw >= 0.0", name="ck_forecast_points_predicted_kw"),
        CheckConstraint("predicted_kwh >= 0.0", name="ck_forecast_points_predicted_kwh"),
        Index("ix_forecast_points_target_ts", "target_timestamp"),
        {"schema": SCHEMA_NAME},
    )

    run_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.forecast_runs.run_id", ondelete="CASCADE"),
        primary_key=True,
    )
    horizon_step: Mapped[int] = mapped_column(Integer, primary_key=True)
    target_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    predicted_kw: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    lower_bound_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    upper_bound_kw: Mapped[float | None] = mapped_column(Float, nullable=True)


class PeakAnalysisRecord(Base):
    """Persisted peak detection, load factor, and demand-risk analysis linked to forecast_runs."""

    __tablename__ = "peak_analyses"
    __table_args__ = (
        CheckConstraint("peak_kw >= 0.0", name="ck_peak_analyses_peak_kw"),
        CheckConstraint("min_kw >= 0.0", name="ck_peak_analyses_min_kw"),
        CheckConstraint("average_kw >= 0.0", name="ck_peak_analyses_avg_kw"),
        CheckConstraint("total_kwh >= 0.0", name="ck_peak_analyses_total_kwh"),
        CheckConstraint("high_risk_hour_count >= 0", name="ck_peak_analyses_high_risk_cnt"),
        CheckConstraint("exceedance_hour_count >= 0", name="ck_peak_analyses_exceed_cnt"),
        CheckConstraint("peak_period_count >= 0", name="ck_peak_analyses_period_cnt"),
        Index("ix_peak_analyses_run_id", "run_id"),
        {"schema": SCHEMA_NAME},
    )

    analysis_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.forecast_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    dataset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.datasets.dataset_id", ondelete="CASCADE"),
        nullable=False,
    )
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    forecast_origin: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    peak_kw: Mapped[float] = mapped_column(Float, nullable=False)
    min_kw: Mapped[float] = mapped_column(Float, nullable=False)
    average_kw: Mapped[float] = mapped_column(Float, nullable=False)
    total_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    load_factor: Mapped[float | None] = mapped_column(Float, nullable=True)
    configured_capacity_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_simulated_capacity: Mapped[bool] = mapped_column(Boolean, nullable=False)
    overall_risk_level: Mapped[str] = mapped_column(String(32), nullable=False)
    high_risk_hour_count: Mapped[int] = mapped_column(Integer, nullable=False)
    exceedance_hour_count: Mapped[int] = mapped_column(Integer, nullable=False)
    peak_period_count: Mapped[int] = mapped_column(Integer, nullable=False)
    result_payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SimulationScenarioRecord(Base):
    """Persisted simulated flexible-load scenario stacked on a forecast run."""

    __tablename__ = "simulation_scenarios"
    __table_args__ = (
        CheckConstraint(
            "scenario_level IN ('low', 'medium', 'high')",
            name="ck_sim_scenarios_level",
        ),
        CheckConstraint("device_count >= 1", name="ck_sim_scenarios_device_count"),
        CheckConstraint("enabled_device_count >= 0", name="ck_sim_scenarios_enabled_count"),
        CheckConstraint("background_total_kwh >= 0.0", name="ck_sim_scenarios_bg_kwh"),
        CheckConstraint("flexible_total_kwh >= 0.0", name="ck_sim_scenarios_flex_kwh"),
        CheckConstraint("original_total_kwh >= 0.0", name="ck_sim_scenarios_orig_kwh"),
        CheckConstraint("original_peak_kw >= 0.0", name="ck_sim_scenarios_orig_peak"),
        Index("ix_sim_scenarios_run_level", "run_id", "scenario_level"),
        {"schema": SCHEMA_NAME},
    )

    scenario_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.forecast_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    dataset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.datasets.dataset_id", ondelete="CASCADE"),
        nullable=False,
    )
    scenario_level: Mapped[str] = mapped_column(String(16), nullable=False)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False)
    device_count: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled_device_count: Mapped[int] = mapped_column(Integer, nullable=False)
    background_total_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    flexible_total_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    original_total_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    original_peak_kw: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    scenario_payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SimulatedDeviceRecord(Base):
    """Individual simulated flexible appliance configuration inside a scenario."""

    __tablename__ = "simulated_devices"
    __table_args__ = (
        CheckConstraint(
            "device_type IN ('ev_charger', 'washing_machine', 'water_heater', 'water_pump')",
            name="ck_sim_devices_type",
        ),
        CheckConstraint("rated_power_kw > 0.0", name="ck_sim_devices_power"),
        CheckConstraint("required_energy_kwh > 0.0", name="ck_sim_devices_energy"),
        CheckConstraint(
            "required_duration_hours >= 1 AND required_duration_hours <= 24",
            name="ck_sim_devices_duration",
        ),
        Index("ix_sim_devices_type", "scenario_id", "device_type"),
        {"schema": SCHEMA_NAME},
    )

    scenario_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.simulation_scenarios.scenario_id", ondelete="CASCADE"),
        primary_key=True,
    )
    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    device_type: Mapped[str] = mapped_column(String(32), nullable=False)
    rated_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    required_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    required_duration_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    earliest_step: Mapped[int] = mapped_column(Integer, nullable=False)
    deadline_step: Mapped[int] = mapped_column(Integer, nullable=False)
    interruptible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_overnight_window: Mapped[bool] = mapped_column(Boolean, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allowed_intervals_json: Mapped[str] = mapped_column(Text, nullable=False)
    original_schedule_json: Mapped[str] = mapped_column(Text, nullable=False)


class OptimizationRunRecord(Base):
    """Persisted MILP peak-load optimization run, solver diagnostics, and result payload."""

    __tablename__ = "optimization_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('optimal', 'feasible', 'infeasible', 'unbounded', 'timeout', 'error')",
            name="ck_opt_runs_status",
        ),
        CheckConstraint("original_peak_kw >= 0.0", name="ck_opt_runs_orig_peak"),
        CheckConstraint("solve_time_seconds >= 0.0", name="ck_opt_runs_solve_time"),
        Index("ix_opt_runs_scenario_id", "scenario_id"),
        {"schema": SCHEMA_NAME},
    )

    optimization_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    scenario_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.simulation_scenarios.scenario_id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.forecast_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    dataset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.datasets.dataset_id", ondelete="CASCADE"),
        nullable=False,
    )
    solver_name: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    is_valid_schedule: Mapped[bool] = mapped_column(Boolean, nullable=False)
    original_peak_kw: Mapped[float] = mapped_column(Float, nullable=False)
    optimized_peak_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    peak_reduction_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    peak_reduction_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    solve_time_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    flexible_energy_preserved: Mapped[bool] = mapped_column(Boolean, nullable=False)
    result_payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApiDeviceRecord(Base):
    """Mutable registered simulated flexible devices managed via REST API CRUD."""

    __tablename__ = "api_devices"
    __table_args__ = (
        CheckConstraint(
            "device_type IN ('ev_charger', 'washing_machine', 'water_heater', 'water_pump')",
            name="ck_api_devices_type",
        ),
        CheckConstraint("rated_power_kw > 0.0", name="ck_api_devices_power"),
        CheckConstraint("required_energy_kwh > 0.0", name="ck_api_devices_energy"),
        CheckConstraint(
            "required_duration_hours >= 1 AND required_duration_hours <= 24",
            name="ck_api_devices_duration",
        ),
        Index("ix_api_devices_dataset_enabled", "dataset_id", "enabled"),
        {"schema": SCHEMA_NAME},
    )

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{SCHEMA_NAME}.datasets.dataset_id", ondelete="CASCADE"),
        nullable=False,
    )
    device_type: Mapped[str] = mapped_column(String(32), nullable=False)
    rated_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    required_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    required_duration_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    earliest_step: Mapped[int] = mapped_column(Integer, nullable=False)
    deadline_step: Mapped[int] = mapped_column(Integer, nullable=False)
    allowed_intervals_json: Mapped[str] = mapped_column(Text, nullable=False)
    interruptible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_overnight_window: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    original_schedule_json: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
