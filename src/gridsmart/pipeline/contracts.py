"""Shared data contracts, version compatibility checks, and safe retry policies."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal, TypeVar

import numpy as np
from pydantic import BaseModel, Field, model_validator

from gridsmart.exceptions import ConfigurationError, DatabaseConnectionError, DataValidationError
from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.schemas import ForecastResponse
from gridsmart.optimization.device_config import DeviceSettings
from gridsmart.optimization.device_schemas import FlexibleDevice, FlexibleLoadScenario
from gridsmart.optimization.device_simulator import compute_device_profiles_and_totals
from gridsmart.optimization.milp_schemas import OptimizationResult

CONTRACT_VERSION = "1.0.0"

T = TypeVar("T")


class RetryPolicy(BaseModel):
    """Bounded exponential-backoff policy reserved strictly for recoverable failures."""

    max_attempts: int = Field(default=3, ge=1, le=10)
    initial_backoff_seconds: float = Field(default=0.05, ge=0.0, le=5.0)
    max_backoff_seconds: float = Field(default=0.5, ge=0.0, le=30.0)


class PipelineStepResult(BaseModel):
    """Auditable status and timing record for one integrated pipeline stage."""

    step_name: str = Field(min_length=1)
    status: Literal["completed", "failed", "skipped"]
    attempts: int = Field(ge=0)
    duration_seconds: float = Field(ge=0.0)
    started_at_utc: datetime
    finished_at_utc: datetime | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    error_type: str | None = None
    error_message: str | None = None


class PipelineExecutionReport(BaseModel):
    """End-to-end execution ledger preventing partially failed runs from appearing successful."""

    execution_id: str = Field(min_length=1)
    mode: Literal["offline_training", "online_replay", "full_e2e"]
    contract_version: str = CONTRACT_VERSION
    overall_status: Literal["completed", "failed"]
    dataset_id: str | None = None
    feature_version: str | None = None
    model_version: str | None = None
    forecast_run_id: str | None = None
    peak_analysis_id: str | None = None
    scenario_id: str | None = None
    optimization_id: str | None = None
    steps: list[PipelineStepResult] = Field(min_length=1)
    metrics: dict[str, Any] = Field(default_factory=dict)
    artifacts: dict[str, str] = Field(default_factory=dict)
    started_at_utc: datetime
    finished_at_utc: datetime
    failed_step: str | None = None
    error_message: str | None = None

    @model_validator(mode="after")
    def _enforce_no_partial_success(self) -> PipelineExecutionReport:
        incomplete = [s.step_name for s in self.steps if s.status != "completed"]
        if self.overall_status == "completed" and (incomplete or self.failed_step is not None):
            raise ValueError(
                f"Execution report cannot claim overall_status='completed' with non-completed "
                f"steps={incomplete} or failed_step={self.failed_step!r}"
            )
        if self.overall_status == "failed" and self.failed_step is None and not incomplete:
            raise ValueError(
                "Execution report with overall_status='failed' must record failed_step or "
                "incomplete steps"
            )
        return self


def execute_with_retry(
    operation: Callable[[], T],
    *,
    policy: RetryPolicy,
    operation_name: str,
    recoverable_exceptions: tuple[type[BaseException], ...] = (DatabaseConnectionError,),
    logger: logging.Logger | None = None,
) -> tuple[T, int]:
    """Execute ``operation`` retrying only explicit recoverable exception classes."""
    attempt = 0
    while True:
        attempt += 1
        try:
            return operation(), attempt
        except recoverable_exceptions as exc:
            if attempt >= policy.max_attempts:
                if logger is not None:
                    logger.error(
                        "recoverable_operation_exhausted_retries",
                        extra={
                            "operation": operation_name,
                            "attempt": attempt,
                            "error": str(exc),
                        },
                    )
                raise
            delay = min(
                policy.max_backoff_seconds,
                policy.initial_backoff_seconds * (2 ** (attempt - 1)),
            )
            if logger is not None:
                logger.warning(
                    "retrying_recoverable_operation",
                    extra={
                        "operation": operation_name,
                        "attempt": attempt,
                        "max_attempts": policy.max_attempts,
                        "backoff_seconds": delay,
                        "error": str(exc),
                    },
                )
            if delay > 0.0:
                time.sleep(delay)


def validate_feature_model_compatibility(
    feature_schema: FeatureSchema,
    frozen_selection: dict[str, Any],
    *,
    model_card: dict[str, Any] | None = None,
    expected_dataset_id: str | None = None,
    expected_model_version: str | None = None,
    supported_schema_major: str = "1",
) -> None:
    """Validate version compatibility and dataset/model lineage before inference."""
    major = feature_schema.schema_version.split(".", 1)[0]
    if major != supported_schema_major:
        raise ConfigurationError(
            f"Incompatible feature schema version '{feature_schema.schema_version}'; "
            f"expected major version '{supported_schema_major}.x'"
        )
    if feature_schema.target_unit != "kW":
        raise DataValidationError(
            f"Incompatible target unit '{feature_schema.target_unit}'; expected 'kW'"
        )
    if expected_dataset_id is not None and feature_schema.dataset_id != expected_dataset_id:
        raise ConfigurationError(
            f"Dataset version mismatch: feature schema binds to '{feature_schema.dataset_id}', "
            f"but workflow requested '{expected_dataset_id}'"
        )

    trial_id = frozen_selection.get("selected_trial_id")
    if not isinstance(trial_id, str) or not trial_id.strip():
        raise ConfigurationError("Frozen model selection missing non-empty 'selected_trial_id'")

    if expected_model_version is not None and trial_id != expected_model_version:
        raise ConfigurationError(
            f"Model version mismatch: loaded approved model '{trial_id}' does not match "
            f"requested version '{expected_model_version}'"
        )

    if frozen_selection.get("held_out_test_used_for_selection") is True:
        raise DataValidationError(
            "Invalid frozen selection metadata: held_out_test_used_for_selection must be False"
        )

    if model_card is not None:
        card_sel = model_card.get("frozen_selection")
        card_trial = (
            card_sel.get("selected_trial_id")
            if isinstance(card_sel, dict)
            else model_card.get("selected_trial_id")
        )
        if card_trial is not None and str(card_trial) != trial_id:
            raise ConfigurationError(
                f"Model artifact inconsistency: frozen_selection='{trial_id}' "
                f"does not match model_card='{card_trial}'"
            )


def validate_scenario_compatibility(
    forecast: ForecastResponse,
    scenario: FlexibleLoadScenario,
    *,
    require_same_forecast_run: bool = True,
) -> None:
    """Ensure a flexible-load scenario aligns strictly with its underlying forecast contract."""
    if forecast.dataset_id != scenario.dataset_id:
        raise DataValidationError(
            f"Incompatible dataset lineage: forecast='{forecast.dataset_id}' "
            f"vs scenario='{scenario.dataset_id}'"
        )
    if forecast.model_version != scenario.model_version:
        raise DataValidationError(
            f"Incompatible model lineage: forecast='{forecast.model_version}' "
            f"vs scenario='{scenario.model_version}'"
        )
    if forecast.forecast_origin != scenario.forecast_origin:
        raise DataValidationError(
            f"Incompatible forecast origin: forecast='{forecast.forecast_origin}' "
            f"vs scenario='{scenario.forecast_origin}'"
        )
    if forecast.horizon_hours != scenario.horizon_hours or forecast.horizon_hours != 24:
        raise DataValidationError(
            f"Incompatible horizon hours: forecast={forecast.horizon_hours}, "
            f"scenario={scenario.horizon_hours}"
        )
    if require_same_forecast_run and forecast.run_id != scenario.run_id:
        raise DataValidationError(
            f"Forecast run mismatch: forecast.run_id='{forecast.run_id}' "
            f"!= scenario.run_id='{scenario.run_id}'"
        )

    ordered_fc = sorted(forecast.predictions, key=lambda pt: pt.horizon_step)
    fc_timestamps = [pt.timestamp_start for pt in ordered_fc]
    if fc_timestamps != scenario.timestamps:
        raise DataValidationError(
            "Scenario 24-hour timestamps do not match forecast timestamps element-by-element"
        )

    if require_same_forecast_run:
        fc_bg = np.asarray([pt.predicted_kw for pt in ordered_fc], dtype=np.float64)
        sc_bg = np.asarray(scenario.background_demand_kw, dtype=np.float64)
        if not np.allclose(fc_bg, sc_bg, rtol=1e-6, atol=1e-4):
            raise DataValidationError(
                "Scenario background demand does not match linked forecast predictions"
            )


def validate_optimization_traceability(
    forecast: ForecastResponse,
    scenario: FlexibleLoadScenario,
    optimization: OptimizationResult,
) -> None:
    """Verify full ID lineage, schedule validation, and energy conservation invariants."""
    validate_scenario_compatibility(forecast, scenario, require_same_forecast_run=True)

    if optimization.dataset_id != forecast.dataset_id:
        raise DataValidationError(
            f"Optimization dataset_id '{optimization.dataset_id}' != '{forecast.dataset_id}'"
        )
    if optimization.run_id != forecast.run_id:
        raise DataValidationError(
            f"Optimization run_id '{optimization.run_id}' != '{forecast.run_id}'"
        )
    if optimization.scenario_id != scenario.scenario_id:
        raise DataValidationError(
            f"Optimization scenario_id '{optimization.scenario_id}' != '{scenario.scenario_id}'"
        )
    if optimization.horizon_hours != 24 or len(optimization.timestamps) != 24:
        raise DataValidationError("Optimization result must span exactly 24 hourly timestamps")
    if optimization.is_valid_schedule:
        if not optimization.flexible_energy_preserved:
            raise DataValidationError(
                "Invalid optimization invariant: valid schedule failed energy conservation check"
            )
        if not optimization.diagnostics.validation_passed:
            raise DataValidationError(
                "Invalid optimization invariant: schedule marked valid but diagnostics failed"
            )


def compare_optimization_scenarios(
    baseline_opt: OptimizationResult,
    candidate_opt: OptimizationResult,
) -> dict[str, Any]:
    """Compare two optimization runs strictly when sharing dataset, run_id, and forecast_origin."""
    if baseline_opt.dataset_id != candidate_opt.dataset_id:
        raise DataValidationError(
            f"Cannot compare runs across different datasets: "
            f"'{baseline_opt.dataset_id}' vs '{candidate_opt.dataset_id}'"
        )
    if baseline_opt.run_id != candidate_opt.run_id:
        raise DataValidationError(
            f"Cannot compare runs across different forecast runs: "
            f"'{baseline_opt.run_id}' vs '{candidate_opt.run_id}'"
        )
    if baseline_opt.forecast_origin != candidate_opt.forecast_origin:
        raise DataValidationError(
            f"Cannot compare runs across different forecast origins: "
            f"'{baseline_opt.forecast_origin}' vs '{candidate_opt.forecast_origin}'"
        )

    both_valid = baseline_opt.is_valid_schedule and candidate_opt.is_valid_schedule
    peak_delta_kw: float | None = None
    if baseline_opt.optimized_peak_kw is not None and candidate_opt.optimized_peak_kw is not None:
        peak_delta_kw = round(baseline_opt.optimized_peak_kw - candidate_opt.optimized_peak_kw, 6)

    return {
        "dataset_id": baseline_opt.dataset_id,
        "run_id": baseline_opt.run_id,
        "forecast_origin": baseline_opt.forecast_origin,
        "baseline_optimization_id": baseline_opt.optimization_id,
        "candidate_optimization_id": candidate_opt.optimization_id,
        "both_valid": both_valid,
        "baseline_optimized_peak_kw": baseline_opt.optimized_peak_kw,
        "candidate_optimized_peak_kw": candidate_opt.optimized_peak_kw,
        "peak_delta_kw": peak_delta_kw,
    }


def build_registered_devices_scenario(
    forecast: ForecastResponse,
    registered_records: Sequence[Any],
    dev_cfg: DeviceSettings,
    *,
    scenario_level: Literal["low", "medium", "high"] = "medium",
    seed_override: int | None = None,
) -> FlexibleLoadScenario:
    """Build and contract-validate a scenario from persisted API device specifications."""
    if not registered_records:
        raise DataValidationError(
            f"No registered API devices found for dataset '{forecast.dataset_id}'"
        )

    ordered_pts = sorted(forecast.predictions, key=lambda p: p.timestamp_start)
    timestamps = [p.timestamp_start for p in ordered_pts]
    bg_kw = [float(p.predicted_kw) for p in ordered_pts]
    devices = [
        FlexibleDevice(
            device_id=r.device_id,
            device_type=r.device_type,
            rated_power_kw=r.rated_power_kw,
            required_energy_kwh=r.required_energy_kwh,
            required_duration_hours=r.required_duration_hours,
            earliest_start_time=timestamps[r.earliest_step],
            completion_deadline=timestamps[r.deadline_step - 1] + timedelta(hours=1),
            earliest_step=r.earliest_step,
            deadline_step=r.deadline_step,
            allowed_intervals=r.allowed_intervals,
            interruptible=r.interruptible,
            is_overnight_window=r.is_overnight_window,
            original_schedule=r.original_schedule,
            enabled=r.enabled,
            is_simulated=True,
            constant_power_assumption=True,
        )
        for r in registered_records
    ]
    profs, flex_kw, total_kw = compute_device_profiles_and_totals(bg_kw, devices)
    sid = str(
        uuid.uuid5(
            uuid.NAMESPACE_DNS,
            f"registered|{forecast.run_id}|{'|'.join(d.device_id for d in devices)}",
        )
    )
    scenario = FlexibleLoadScenario(
        scenario_id=sid,
        run_id=forecast.run_id,
        dataset_id=forecast.dataset_id,
        model_version=forecast.model_version,
        scenario_level=scenario_level,
        random_seed=seed_override or dev_cfg.simulation.random_seed,
        forecast_origin=forecast.forecast_origin,
        horizon_hours=24,
        timestamps=timestamps,
        is_simulated_devices=True,
        modeling_assumptions=dev_cfg.simulation.constant_power_assumption_note,
        device_count=len(devices),
        enabled_device_count=sum(1 for d in devices if d.enabled),
        devices=devices,
        device_profiles=profs,
        background_demand_kw=bg_kw,
        flexible_demand_kw=flex_kw,
        original_total_demand_kw=total_kw,
        background_total_kwh=float(sum(bg_kw)),
        flexible_total_kwh=float(sum(flex_kw)),
        original_total_kwh=float(sum(total_kw)),
        background_peak_kw=float(max(bg_kw)),
        original_peak_kw=float(max(total_kw)),
    )
    validate_scenario_compatibility(forecast, scenario, require_same_forecast_run=True)
    return scenario
