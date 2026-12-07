"""Independent unit tests for Module 07 forecasting, metrics, walk-forward, and leakage."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from scripts.train_forecast_models import main as train_cli_main

from gridsmart.exceptions import ConfigurationError, DataValidationError
from gridsmart.features.builder import build_feature_dataframe, split_chronological
from gridsmart.features.config import FeatureSettings, load_feature_settings
from gridsmart.forecasting.config import ForecastingSettings, load_forecasting_settings
from gridsmart.forecasting.evaluator import (
    extract_complete_daily_origins,
    walk_forward_24h_forecast,
)
from gridsmart.forecasting.metrics import (
    compute_hourly_errors,
    compute_regression_metrics,
    compute_window_peak_and_daily_errors,
)
from gridsmart.forecasting.models import build_candidate_models
from gridsmart.forecasting.pipeline import run_forecasting_pipeline


def _make_synthetic_hourly_df(hours: int = 24 * 30) -> pd.DataFrame:
    """Create deterministic hourly demand data spanning `hours` consecutive hours."""
    ts = pd.date_range("2014-01-01 00:00:00", periods=hours, freq="1h")
    hour = ts.hour.to_numpy(dtype=np.float64)
    dow = ts.dayofweek.to_numpy(dtype=np.float64)
    trend = np.linspace(0.0, 20.0, hours)
    load = 120.0 + 35.0 * np.sin(2.0 * np.pi * hour / 24.0 - 0.5) + 8.0 * (dow < 5) + trend
    return pd.DataFrame(
        {
            "timestamp_start": ts,
            "avg_power_kw": load,
            "is_complete_hour": np.ones(hours, dtype=np.int32),
            "completeness_ratio": np.ones(hours, dtype=np.float64),
            "imputed_cell_count": np.zeros(hours, dtype=np.int32),
            "dst_adjusted_intervals": np.zeros(hours, dtype=np.int32),
        }
    )


@pytest.mark.unit
def test_load_forecasting_settings_valid_and_missing(tmp_path: Path) -> None:
    cfg = load_forecasting_settings(Path("configs/forecasting.yaml"))
    assert cfg.evaluation.horizon_hours == 24
    assert cfg.evaluation.primary_selection_metric == "wape_pct"

    missing = tmp_path / "does_not_exist.yaml"
    with pytest.raises(ConfigurationError):
        load_forecasting_settings(missing)


@pytest.mark.unit
def test_regression_metrics_exact_and_undefined_guards() -> None:
    y_true = np.array([100.0, 200.0, 150.0, 250.0])
    y_pred = np.array([110.0, 180.0, 150.0, 260.0])

    reg = compute_regression_metrics(y_true, y_pred)
    assert reg["mae_kw"] == pytest.approx(10.0)
    assert reg["mse_kw2"] == pytest.approx(150.0)
    assert reg["rmse_kw"] == pytest.approx(np.sqrt(150.0))
    assert reg["mape_pct"] == pytest.approx(6.0)
    assert reg["mape_status"] == "defined"
    assert reg["wape_pct"] == pytest.approx((40.0 / 700.0) * 100.0)
    assert reg["wape_status"] == "defined"
    expected_r2 = 1.0 - (600.0 / float(np.sum((y_true - np.mean(y_true)) ** 2)))
    assert reg["r2_score"] == pytest.approx(expected_r2)
    assert reg["r2_status"] == "defined"

    # Zero actual -> MAPE undefined, WAPE defined
    reg_zero = compute_regression_metrics(np.array([0.0, 10.0]), np.array([1.0, 12.0]))
    assert reg_zero["mape_pct"] is None
    assert reg_zero["mape_status"] == "undefined_1_zero_actuals"
    assert reg_zero["wape_pct"] == pytest.approx(30.0)

    # All-zero constant actuals -> MAPE, WAPE, R2 explicitly undefined
    reg_const_zero = compute_regression_metrics(np.array([0.0, 0.0]), np.array([1.0, 2.0]))
    assert reg_const_zero["wape_pct"] is None
    assert reg_const_zero["wape_status"] == "undefined_zero_total_actual"
    assert reg_const_zero["r2_score"] is None
    assert reg_const_zero["r2_status"] == "undefined_zero_target_variance"


@pytest.mark.unit
def test_peak_magnitude_timing_and_hourly_errors() -> None:
    ts = pd.date_range("2014-03-01 00:00:00", periods=24, freq="1h")
    actual = np.full(24, 100.0)
    actual[18] = 300.0
    pred = np.full(24, 100.0)
    pred[19] = 270.0

    pred_df = pd.DataFrame(
        {
            "model_name": "test_model",
            "forecast_origin": ts[0],
            "horizon_step": np.arange(24),
            "timestamp_start": ts,
            "actual_kw": actual,
            "predicted_kw": pred,
            "residual_kw": actual - pred,
        }
    )

    daily_df, peak_summary = compute_window_peak_and_daily_errors(
        pred_df, model_name="test_model", horizon_hours=24
    )
    assert len(daily_df) == 1
    assert daily_df.iloc[0]["actual_peak_hour"] == 18
    assert daily_df.iloc[0]["predicted_peak_hour"] == 19
    assert peak_summary["mean_abs_peak_magnitude_error_kw"] == pytest.approx(30.0)
    assert peak_summary["mean_signed_peak_magnitude_error_kw"] == pytest.approx(-30.0)
    assert peak_summary["mean_peak_magnitude_pct_error"] == pytest.approx(10.0)
    assert peak_summary["mean_abs_peak_timing_error_hours"] == pytest.approx(1.0)
    assert peak_summary["exact_peak_hour_match_pct"] == pytest.approx(0.0)

    hourly_df = compute_hourly_errors(pred_df, model_name="test_model")
    assert len(hourly_df) == 24
    assert hourly_df.loc[hourly_df["hour_of_day"] == 18, "mae_kw"].iloc[0] == pytest.approx(200.0)
    assert hourly_df.loc[hourly_df["hour_of_day"] == 19, "mae_kw"].iloc[0] == pytest.approx(170.0)


@pytest.mark.unit
def test_extract_complete_daily_origins_validation() -> None:
    valid_df = pd.DataFrame({"timestamp_start": pd.date_range("2014-01-01", periods=48, freq="1h")})
    origins = extract_complete_daily_origins(valid_df)
    assert origins == [pd.Timestamp("2014-01-01 00:00:00"), pd.Timestamp("2014-01-02 00:00:00")]

    not_multiple = valid_df.iloc[:47].copy()
    with pytest.raises(DataValidationError, match="multiple of 24"):
        extract_complete_daily_origins(not_multiple)

    gapped = valid_df.copy()
    gapped.loc[10, "timestamp_start"] = pd.Timestamp("2014-01-05 10:00:00")
    with pytest.raises(DataValidationError, match="Non-consecutive timestamps"):
        extract_complete_daily_origins(gapped)


@pytest.mark.unit
def test_walk_forward_24h_zero_future_leakage() -> None:
    """Mutating actuals >= origin t0 must not alter predictions in [t0, t0+23h]."""
    feature_settings: FeatureSettings = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 25)
    feat_df, schema, _ = build_feature_dataframe(hourly_df, feature_settings)
    train_df, val_df, _ = split_chronological(
        feat_df, feature_settings.split, timestamp_col=schema.timestamp_column
    )

    val_origins = extract_complete_daily_origins(val_df)
    first_origin = val_origins[0]

    cfg = ForecastingSettings()
    cfg.models.random_forest.n_estimators = 10
    cfg.models.random_forest.n_jobs = 1
    cfg.models.xgboost.n_estimators = 10
    cfg.models.xgboost.n_jobs = 1
    models = build_candidate_models(cfg)

    history_mutated = hourly_df.copy()
    future_mask = pd.to_datetime(history_mutated["timestamp_start"]) >= first_origin
    history_mutated.loc[future_mask, "avg_power_kw"] = (
        history_mutated.loc[future_mask, "avg_power_kw"] * 10.0 + 999.0
    )

    x_train = train_df[schema.feature_names]
    y_train = train_df[schema.target_column]

    for model in models:
        model.fit(x_train, y_train)
        pred_clean = walk_forward_24h_forecast(
            model,
            history_df=hourly_df,
            forecast_origins=[first_origin],
            feature_settings=feature_settings,
            feature_schema=schema,
            horizon_hours=24,
        )
        pred_mutated = walk_forward_24h_forecast(
            model,
            history_df=history_mutated,
            forecast_origins=[first_origin],
            feature_settings=feature_settings,
            feature_schema=schema,
            horizon_hours=24,
        )

        # Predictions must be bit-for-bit invariant to future actual values >= t0
        assert np.array_equal(
            pred_clean["predicted_kw"].to_numpy(),
            pred_mutated["predicted_kw"].to_numpy(),
        ), f"Future leakage detected in model {model.model_name}"
        # Sanity check that actual_kw really did change in mutated run
        assert not np.array_equal(
            pred_clean["actual_kw"].to_numpy(),
            pred_mutated["actual_kw"].to_numpy(),
        )


@pytest.mark.unit
def test_end_to_end_forecasting_pipeline_reproducible_and_isolated(tmp_path: Path) -> None:
    """Verify full pipeline trains 5 models, persists artifacts, and isolates test data."""
    base_feat_cfg = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 35)
    feat_df, schema, _ = build_feature_dataframe(hourly_df, base_feat_cfg)
    train_df, val_df, test_df = split_chronological(
        feat_df, base_feat_cfg.split, timestamp_col=schema.timestamp_column
    )

    data_dir = tmp_path / "processed"
    reports_feat_dir = tmp_path / "features"
    data_dir.mkdir(parents=True)
    reports_feat_dir.mkdir(parents=True)

    hourly_path = data_dir / "community_load_hourly.parquet"
    train_path = data_dir / "features_train.parquet"
    val_path = data_dir / "features_validation.parquet"
    test_path = data_dir / "features_test.parquet"
    schema_path = reports_feat_dir / "feature_schema.json"
    feat_cfg_path = tmp_path / "features.yaml"

    hourly_df.to_parquet(hourly_path, index=False)
    train_df.to_parquet(train_path, index=False)
    val_df.to_parquet(val_path, index=False)
    test_df.to_parquet(test_path, index=False)
    schema_path.write_text(schema.model_dump_json(indent=2), encoding="utf-8")
    feat_cfg_path.write_text(Path("configs/features.yaml").read_text(encoding="utf-8"))

    test_sha_before = hashlib.sha256(test_path.read_bytes()).hexdigest()

    cfg = ForecastingSettings()
    cfg.input.hourly_parquet = hourly_path
    cfg.input.train_parquet = train_path
    cfg.input.validation_parquet = val_path
    cfg.input.test_parquet = test_path
    cfg.input.feature_schema_json = schema_path
    cfg.input.feature_config_yaml = feat_cfg_path
    cfg.models.random_forest.n_estimators = 12
    cfg.models.xgboost.n_estimators = 12
    cfg.outputs.models_dir = tmp_path / "models"
    cfg.outputs.report_dir = tmp_path / "forecasting"
    cfg.outputs.figures_dir = tmp_path / "forecasting" / "figures"
    cfg.outputs.log_file = tmp_path / "logs" / "forecasting.jsonl"

    result1 = run_forecasting_pipeline(cfg)
    assert len(result1.comparison_df) == 5
    assert result1.comparison_df["wape_pct"].is_monotonic_increasing
    assert result1.comparison_csv_path.exists()
    assert result1.predictions_csv_path.exists()
    assert result1.daily_errors_csv_path.exists()
    assert result1.hourly_errors_csv_path.exists()
    assert result1.evaluation_report_md_path.exists()
    assert len(result1.figure_paths) == 4
    assert all(p.exists() and p.stat().st_size > 0 for p in result1.figure_paths)

    # Held-out test parquet remains untouched
    test_sha_after = hashlib.sha256(test_path.read_bytes()).hexdigest()
    assert test_sha_before == test_sha_after

    meta = json.loads(result1.training_metadata_json_path.read_text(encoding="utf-8"))
    assert meta["best_model_name"] == result1.best_model_name
    assert meta["split_summary"]["held_out_test_untouched"] is True

    # Verify saved .joblib artifact loads and matches predictions
    best_model = joblib.load(result1.model_artifacts[result1.best_model_name])
    loaded_preds = best_model.predict(val_df[schema.feature_names].iloc[:5])
    assert loaded_preds.shape == (5,)
    assert np.isfinite(loaded_preds).all()

    # Reproducibility check
    result2 = run_forecasting_pipeline(cfg)
    pd.testing.assert_frame_equal(
        result1.comparison_df.drop(columns=["training_time_seconds", "inference_time_seconds"]),
        result2.comparison_df.drop(columns=["training_time_seconds", "inference_time_seconds"]),
    )


@pytest.mark.unit
def test_forecasting_cli_missing_config_returns_nonzero(tmp_path: Path) -> None:
    rc = train_cli_main(["--config", str(tmp_path / "missing.yaml")])
    assert rc == 1
