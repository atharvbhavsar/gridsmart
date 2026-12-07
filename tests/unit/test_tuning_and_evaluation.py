"""Automated tests for Module 08 tuning, direct vs recursive, and held-out test isolation."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from scripts.tune_and_evaluate import main as tune_cli_main

from gridsmart.exceptions import ConfigurationError
from gridsmart.features.builder import build_feature_dataframe, split_chronological
from gridsmart.features.config import load_feature_settings
from gridsmart.forecasting.breakdowns import (
    compute_day_type_errors,
    compute_horizon_errors,
    compute_seasonal_errors,
)
from gridsmart.forecasting.direct import (
    DirectMultiHorizonXGBModel,
    walk_forward_direct_24h_forecast,
)
from gridsmart.forecasting.evaluator import extract_complete_daily_origins
from gridsmart.forecasting.tuning import run_tuning_and_evaluation_pipeline
from gridsmart.forecasting.tuning_config import (
    RandomForestTrialConfig,
    TuningSettings,
    XGBoostTrialConfig,
    load_tuning_settings,
)


def _make_synthetic_hourly_df(hours: int = 24 * 35) -> pd.DataFrame:
    ts = pd.date_range("2014-01-01 00:00:00", periods=hours, freq="1h")
    hour = ts.hour.to_numpy(dtype=np.float64)
    dow = ts.dayofweek.to_numpy(dtype=np.float64)
    trend = np.linspace(0.0, 25.0, hours)
    load = 130.0 + 30.0 * np.sin(2.0 * np.pi * hour / 24.0 - 0.4) + 10.0 * (dow < 5) + trend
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
def test_load_tuning_settings_budget_and_errors(tmp_path: Path) -> None:
    cfg = load_tuning_settings(Path("configs/tuning.yaml"))
    assert cfg.tuning.horizon_hours == 24
    assert cfg.tuning.primary_selection_metric == "wape_pct"
    assert cfg.tuning.n_jobs == 1
    assert len(cfg.tuning.xgboost_grid) >= 5
    # Verify XGBoost grid sweeps multiple learning rates, depths, n_estimators, and reg_lambda
    assert len({t.learning_rate for t in cfg.tuning.xgboost_grid}) >= 3
    assert len({t.max_depth for t in cfg.tuning.xgboost_grid}) >= 3
    assert len({t.n_estimators for t in cfg.tuning.xgboost_grid}) >= 3
    assert len({t.reg_lambda for t in cfg.tuning.xgboost_grid}) >= 3

    with pytest.raises(ConfigurationError):
        load_tuning_settings(tmp_path / "missing_tuning.yaml")


@pytest.mark.unit
def test_subgroup_breakdowns_horizon_daytype_and_season() -> None:
    # Two dates spanning Winter weekday (2014-01-03 Fri) and Summer weekend (2014-07-05 Sat)
    ts_winter = pd.date_range("2014-01-03 00:00:00", periods=24, freq="1h")
    ts_summer = pd.date_range("2014-07-05 00:00:00", periods=24, freq="1h")
    all_ts = ts_winter.append(ts_summer)
    actual = np.full(48, 100.0)
    pred = np.concatenate([np.full(24, 95.0), np.full(24, 110.0)])

    pred_df = pd.DataFrame(
        {
            "model_name": "m1",
            "forecast_origin": np.repeat([ts_winter[0], ts_summer[0]], 24),
            "horizon_step": np.tile(np.arange(1, 25), 2),
            "timestamp_start": all_ts,
            "actual_kw": actual,
            "predicted_kw": pred,
            "residual_kw": actual - pred,
        }
    )

    h_df = compute_horizon_errors(pred_df, model_name="m1")
    assert len(h_df) == 24
    assert h_df["mae_kw"].iloc[0] == pytest.approx(7.5)
    assert h_df["wape_pct"].iloc[0] == pytest.approx(7.5)

    dt_df = compute_day_type_errors(pred_df, model_name="m1")
    assert dt_df["day_type"].tolist() == ["Weekday", "Weekend"]
    assert dt_df.loc[dt_df["day_type"] == "Weekday", "mae_kw"].iloc[0] == pytest.approx(5.0)
    assert dt_df.loc[dt_df["day_type"] == "Weekend", "mae_kw"].iloc[0] == pytest.approx(10.0)

    sn_df = compute_seasonal_errors(pred_df, model_name="m1")
    assert sn_df["season"].tolist() == ["Winter", "Summer"]
    assert sn_df.loc[sn_df["season"] == "Winter", "wape_pct"].iloc[0] == pytest.approx(5.0)
    assert sn_df.loc[sn_df["season"] == "Summer", "wape_pct"].iloc[0] == pytest.approx(10.0)


@pytest.mark.unit
def test_direct_multi_horizon_zero_future_leakage() -> None:
    """Direct 24-horizon predictions must be bit-for-bit invariant to actuals >= origin."""
    feature_settings = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 25)
    feat_df, schema, _ = build_feature_dataframe(hourly_df, feature_settings)
    train_df, val_df, _ = split_chronological(
        feat_df, feature_settings.split, timestamp_col=schema.timestamp_column
    )
    origin = extract_complete_daily_origins(val_df)[0]

    direct = DirectMultiHorizonXGBModel(n_estimators=10, max_depth=3, n_jobs=1, random_seed=42)
    direct.fit_on_split(train_df, feature_settings=feature_settings, feature_schema=schema)

    pred_clean = walk_forward_direct_24h_forecast(
        direct,
        history_df=hourly_df,
        forecast_origins=[origin],
        feature_settings=feature_settings,
        feature_schema=schema,
        horizon_hours=24,
    )

    mutated = hourly_df.copy()
    mask = pd.to_datetime(mutated["timestamp_start"]) >= origin
    mutated.loc[mask, "avg_power_kw"] = mutated.loc[mask, "avg_power_kw"] * 10.0 + 777.0

    pred_mutated = walk_forward_direct_24h_forecast(
        direct,
        history_df=mutated,
        forecast_origins=[origin],
        feature_settings=feature_settings,
        feature_schema=schema,
        horizon_hours=24,
    )

    assert np.array_equal(
        pred_clean["predicted_kw"].to_numpy(),
        pred_mutated["predicted_kw"].to_numpy(),
    )
    assert not np.array_equal(
        pred_clean["actual_kw"].to_numpy(),
        pred_mutated["actual_kw"].to_numpy(),
    )


@pytest.mark.unit
def test_tuning_pipeline_test_isolation_and_outputs(tmp_path: Path) -> None:
    """Verify altering held-out test targets leaves validation tuning and selection unchanged."""
    feat_cfg = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 35)
    feat_df, schema, _ = build_feature_dataframe(hourly_df, feat_cfg)
    train_df, val_df, test_df = split_chronological(
        feat_df, feat_cfg.split, timestamp_col=schema.timestamp_column
    )

    shared_dir = tmp_path / "shared"
    shared_dir.mkdir()
    train_path = shared_dir / "train.parquet"
    val_path = shared_dir / "val.parquet"
    schema_path = shared_dir / "schema.json"
    feat_cfg_path = shared_dir / "features.yaml"

    train_df.to_parquet(train_path, index=False)
    val_df.to_parquet(val_path, index=False)
    schema_path.write_text(schema.model_dump_json(indent=2), encoding="utf-8")
    feat_cfg_path.write_text(Path("configs/features.yaml").read_text(encoding="utf-8"))

    def _build_cfg(
        run_name: str, hourly_src: pd.DataFrame, test_src: pd.DataFrame
    ) -> TuningSettings:
        r_dir = tmp_path / run_name
        r_dir.mkdir()
        h_p = r_dir / "hourly.parquet"
        t_p = r_dir / "test.parquet"
        hourly_src.to_parquet(h_p, index=False)
        test_src.to_parquet(t_p, index=False)

        cfg = TuningSettings()
        cfg.input.hourly_parquet = h_p
        cfg.input.train_parquet = train_path
        cfg.input.validation_parquet = val_path
        cfg.input.test_parquet = t_p
        cfg.input.feature_schema_json = schema_path
        cfg.input.feature_config_yaml = feat_cfg_path
        cfg.tuning.retrain_on_train_val = True
        cfg.tuning.evaluate_direct_comparison = True
        cfg.tuning.xgboost_grid = [
            XGBoostTrialConfig(
                trial_id="xgb_t1",
                n_estimators=12,
                learning_rate=0.1,
                max_depth=4,
                subsample=0.85,
                colsample_bytree=0.85,
                reg_lambda=1.0,
            ),
            XGBoostTrialConfig(
                trial_id="xgb_t2",
                n_estimators=16,
                learning_rate=0.05,
                max_depth=3,
                subsample=0.90,
                colsample_bytree=0.90,
                reg_lambda=2.0,
            ),
        ]
        cfg.tuning.random_forest_grid = [
            RandomForestTrialConfig(
                trial_id="rf_t1",
                n_estimators=10,
                max_depth=8,
                min_samples_leaf=2,
            )
        ]
        cfg.outputs.models_dir = r_dir / "models"
        cfg.outputs.report_dir = r_dir / "reports"
        cfg.outputs.figures_dir = r_dir / "reports" / "figures"
        cfg.outputs.log_file = r_dir / "logs" / "tuning.jsonl"
        return cfg

    cfg_clean = _build_cfg("run_clean", hourly_df, test_df)
    res_clean = run_tuning_and_evaluation_pipeline(cfg_clean)

    # 3 baselines + 1 RF + 2 XGB + 1 Direct comparison = 7 trials
    assert len(res_clean.leaderboard_df) == 7
    assert res_clean.leaderboard_df["wape_pct"].is_monotonic_increasing
    assert res_clean.final_model_path.exists()
    assert res_clean.frozen_selection_json_path.exists()
    assert res_clean.model_card_md_path.exists()
    assert res_clean.model_card_json_path.exists()
    assert res_clean.comparison_report_md_path.exists()
    assert len(res_clean.figure_paths) == 4
    assert all(p.exists() and p.stat().st_size > 0 for p in res_clean.figure_paths)

    loaded_final = joblib.load(res_clean.final_model_path)
    assert hasattr(loaded_final, "predict")

    # Perturb ONLY held-out test records (>= test_start) dramatically
    test_start = pd.Timestamp(test_df["timestamp_start"].min())
    hourly_alt = hourly_df.copy()
    test_mask = pd.to_datetime(hourly_alt["timestamp_start"]) >= test_start
    hourly_alt.loc[test_mask, "avg_power_kw"] = (
        hourly_alt.loc[test_mask, "avg_power_kw"] * 4.0 + 500.0
    )
    test_alt = test_df.copy()
    test_alt["avg_power_kw"] = test_alt["avg_power_kw"] * 4.0 + 500.0

    cfg_alt = _build_cfg("run_alt", hourly_alt, test_alt)
    res_alt = run_tuning_and_evaluation_pipeline(cfg_alt)

    # Validation leaderboard and frozen selection MUST remain invariant to held-out test changes
    pd.testing.assert_frame_equal(
        res_clean.leaderboard_df.drop(columns=["training_time_seconds", "inference_time_seconds"]),
        res_alt.leaderboard_df.drop(columns=["training_time_seconds", "inference_time_seconds"]),
    )
    sel_clean = json.loads(res_clean.frozen_selection_json_path.read_text(encoding="utf-8"))
    sel_alt = json.loads(res_alt.frozen_selection_json_path.read_text(encoding="utf-8"))
    assert sel_clean["selected_trial_id"] == sel_alt["selected_trial_id"]
    assert sel_clean["hyperparameters"] == sel_alt["hyperparameters"]
    assert sel_clean["held_out_test_used_for_selection"] is False

    # Confirm test metrics reflect the perturbed held-out targets
    assert (
        res_clean.test_comparison_df["mae_kw"].iloc[0]
        != res_alt.test_comparison_df["mae_kw"].iloc[0]
    )


@pytest.mark.unit
def test_tuning_cli_missing_config_returns_nonzero(tmp_path: Path) -> None:
    assert tune_cli_main(["--config", str(tmp_path / "missing.yaml")]) == 1
