"""Unit tests for Module 16 shared data contracts, retry policy, and compatibility checks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from gridsmart.exceptions import ConfigurationError, DatabaseConnectionError, DataValidationError
from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_simulator import generate_simulated_devices
from gridsmart.optimization.milp_config import load_optimization_settings
from gridsmart.optimization.milp_optimizer import optimize_peak_load
from gridsmart.pipeline.contracts import (
    PipelineExecutionReport,
    PipelineStepResult,
    RetryPolicy,
    compare_optimization_scenarios,
    execute_with_retry,
    validate_feature_model_compatibility,
    validate_optimization_traceability,
    validate_scenario_compatibility,
)


def _sample_schema(dataset_id: str = "ds_v1", schema_version: str = "1.0") -> FeatureSchema:
    return FeatureSchema(
        schema_version=schema_version,
        dataset_id=dataset_id,
        feature_version="1.0.0",
        timestamp_column="timestamp_start",
        target_column="avg_power_kw",
        target_unit="kW",
        max_lookback_hours=168,
        feature_names=["hour_of_day"],
        features=[],
    )


def _sample_forecast(
    *,
    run_id: str = "run-1",
    dataset_id: str = "ds_v1",
    model_version: str = "xgb_v1",
    origin: datetime = datetime(2014, 8, 1, 0, 0, 0),
) -> ForecastResponse:
    pts = [
        ForecastPoint(
            horizon_step=i + 1,
            timestamp_start=origin + timedelta(hours=i),
            predicted_kw=250000.0 + (i * 500.0),
            predicted_kwh=250000.0 + (i * 500.0),
        )
        for i in range(24)
    ]
    return ForecastResponse(
        run_id=run_id,
        dataset_id=dataset_id,
        model_version=model_version,
        model_family="xgboost",
        forecast_strategy="recursive",
        feature_version="1.0.0",
        execution_mode="historical_replay",
        forecast_origin=origin,
        horizon_hours=24,
        history_start=origin - timedelta(hours=168),
        history_end=origin - timedelta(hours=1),
        history_rows_used=168,
        uncertainty_method="none",
        summary_peak_kw=max(p.predicted_kw for p in pts),
        summary_total_kwh=sum(p.predicted_kwh for p in pts),
        predictions=pts,
    )


@pytest.mark.unit
def test_partial_failure_cannot_report_overall_completed() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValueError, match="cannot claim overall_status='completed'"):
        PipelineExecutionReport(
            execution_id="exec-bad",
            mode="online_replay",
            overall_status="completed",
            steps=[
                PipelineStepResult(
                    step_name="step1",
                    status="completed",
                    attempts=1,
                    duration_seconds=0.1,
                    started_at_utc=now,
                    finished_at_utc=now,
                ),
                PipelineStepResult(
                    step_name="step2",
                    status="failed",
                    attempts=1,
                    duration_seconds=0.1,
                    started_at_utc=now,
                    finished_at_utc=now,
                    error_type="DataValidationError",
                    error_message="boom",
                ),
            ],
            started_at_utc=now,
            finished_at_utc=now,
        )


@pytest.mark.unit
def test_execute_with_retry_retries_transient_db_only() -> None:
    attempts = {"count": 0}

    def flaky_db_op() -> str:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise DatabaseConnectionError("transient connection drop")
        return "connected"

    res, used = execute_with_retry(
        flaky_db_op,
        policy=RetryPolicy(max_attempts=3, initial_backoff_seconds=0.0, max_backoff_seconds=0.0),
        operation_name="test_db_ping",
    )
    assert res == "connected"
    assert used == 3

    det_calls = {"count": 0}

    def deterministic_fail() -> None:
        det_calls["count"] += 1
        raise DataValidationError("invalid payload")

    with pytest.raises(DataValidationError):
        execute_with_retry(
            deterministic_fail,
            policy=RetryPolicy(
                max_attempts=3, initial_backoff_seconds=0.0, max_backoff_seconds=0.0
            ),
            operation_name="test_deterministic",
        )
    assert det_calls["count"] == 1


@pytest.mark.unit
def test_compatibility_guards_reject_mismatched_versions_and_scenarios() -> None:
    schema = _sample_schema()
    selection = {"selected_trial_id": "xgb_v1", "held_out_test_used_for_selection": False}
    card = {"frozen_selection": {"selected_trial_id": "xgb_v1"}}
    validate_feature_model_compatibility(
        schema, selection, model_card=card, expected_dataset_id="ds_v1"
    )

    with pytest.raises(ConfigurationError, match="Incompatible feature schema version"):
        validate_feature_model_compatibility(_sample_schema(schema_version="2.0"), selection)

    with pytest.raises(ConfigurationError, match="Dataset version mismatch"):
        validate_feature_model_compatibility(schema, selection, expected_dataset_id="other_ds")

    with pytest.raises(ConfigurationError, match="Model version mismatch"):
        validate_feature_model_compatibility(
            schema, selection, expected_model_version="wrong_model"
        )

    with pytest.raises(ConfigurationError, match="Model artifact inconsistency"):
        validate_feature_model_compatibility(
            schema, selection, model_card={"frozen_selection": {"selected_trial_id": "other_trial"}}
        )

    dev_cfg = load_device_settings()
    opt_cfg = load_optimization_settings()
    fc_a = _sample_forecast(run_id="run-a", origin=datetime(2014, 8, 1, 0, 0, 0))
    fc_b = _sample_forecast(run_id="run-b", origin=datetime(2014, 8, 2, 0, 0, 0))

    scen_a = generate_simulated_devices(fc_a, dev_cfg, scenario_level="low", seed_override=42)
    scen_b = generate_simulated_devices(fc_b, dev_cfg, scenario_level="low", seed_override=42)

    with pytest.raises(DataValidationError, match="Incompatible forecast origin"):
        validate_scenario_compatibility(fc_a, scen_b)

    opt_a = optimize_peak_load(scen_a, opt_cfg)
    opt_b = optimize_peak_load(scen_b, opt_cfg)
    validate_optimization_traceability(fc_a, scen_a, opt_a)

    with pytest.raises(DataValidationError, match="different forecast runs"):
        compare_optimization_scenarios(opt_a, opt_b)
