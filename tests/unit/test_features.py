"""Unit tests for Module 06 causal feature engineering, schema, and splits."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scripts.build_features import main as build_features_main

from gridsmart.exceptions import ConfigurationError, DataValidationError
from gridsmart.features.builder import (
    build_feature_dataframe,
    build_inference_feature_row,
    validate_feature_frame,
)
from gridsmart.features.config import FeatureSettings, load_feature_settings
from gridsmart.features.pipeline import run_feature_pipeline


def _hourly_fixture(periods: int = 300, *, drop_index: int | None = None) -> pd.DataFrame:
    idx = pd.date_range("2012-01-01 00:00:00", periods=periods, freq="1h")
    # Distinct deterministic monotonically changing curve: 100 + i
    vals = np.arange(periods, dtype=np.float64) + 100.0
    df = pd.DataFrame(
        {
            "dataset_id": ["ds1"] * periods,
            "timestamp_start": idx,
            "avg_power_kw": vals,
            "energy_kwh": vals,
            "peak_15min_kw": vals + 5.0,
            "min_15min_kw": vals - 5.0,
            "customer_count": [10] * periods,
            "observed_intervals": [4] * periods,
            "expected_intervals": [4] * periods,
            "completeness_ratio": [1.0] * periods,
            "is_complete_hour": [True] * periods,
            "imputed_interval_count": [0] * periods,
            "imputed_cell_count": [i % 3 for i in range(periods)],
            "dst_adjusted_intervals": [0] * periods,
            "suspicious_spike_count": [0] * periods,
            "is_simulated_aggregate": [True] * periods,
        }
    )
    if drop_index is not None:
        df = df.drop(index=drop_index).reset_index(drop=True)
    return df


def _test_settings(
    tmp_path,
    hourly_parquet,
    *,
    insufficient_policy: str = "drop_and_log",
) -> FeatureSettings:
    base = load_feature_settings("configs/features.yaml")
    return base.model_copy(
        update={
            "input": base.input.model_copy(update={"hourly_parquet": hourly_parquet}),
            "features": base.features.model_copy(
                update={"insufficient_history_policy": insufficient_policy}
            ),
            "outputs": base.outputs.model_copy(
                update={
                    "processed_dir": tmp_path / "processed",
                    "report_dir": tmp_path / "reports" / "features",
                    "log_file": tmp_path / "logs" / "features.jsonl",
                }
            ),
        }
    )


@pytest.mark.unit
def test_load_feature_settings_and_validation_errors(tmp_path) -> None:
    settings = load_feature_settings("configs/features.yaml")
    assert settings.features.lag_hours == [1, 2, 24, 48, 168]
    assert settings.split.train_ratio == pytest.approx(0.70)

    with pytest.raises(ConfigurationError, match="not found"):
        load_feature_settings(tmp_path / "missing.yaml")

    bad_split = tmp_path / "bad_split.yaml"
    bad_split.write_text(
        "dataset:\n  dataset_id: ds\n  feature_version: '1'\n"
        "split:\n  train_ratio: 0.6\n  validation_ratio: 0.2\n  test_ratio: 0.1\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="sum to 1.0"):
        load_feature_settings(bad_split)


@pytest.mark.unit
def test_exact_lag_rolling_cyclical_math_and_zero_target_leakage(tmp_path) -> None:
    hourly_df = _hourly_fixture(periods=220)
    settings = _test_settings(tmp_path, tmp_path / "unused.parquet")

    feat_df, schema, stats = build_feature_dataframe(hourly_df, settings)
    assert stats.dropped_insufficient_history_rows == 168
    assert stats.retained_rows == 52  # 220 - 168

    # First valid row is index 168 (2012-01-08 00:00:00, Sunday -> day_of_week=6, is_weekend=1)
    row0 = feat_df.iloc[0]
    assert row0["timestamp_start"] == pd.Timestamp("2012-01-08 00:00:00")
    assert row0["avg_power_kw"] == pytest.approx(268.0)
    assert int(row0["hour_of_day"]) == 0
    assert int(row0["day_of_week"]) == 6
    assert int(row0["month"]) == 1
    assert int(row0["is_weekend"]) == 1
    assert row0["hour_sin"] ** 2 + row0["hour_cos"] ** 2 == pytest.approx(1.0)
    assert row0["dow_sin"] ** 2 + row0["dow_cos"] ** 2 == pytest.approx(1.0)

    # Exact lags: 100 + (168 - lag)
    assert row0["lag_1h"] == pytest.approx(267.0)
    assert row0["lag_2h"] == pytest.approx(266.0)
    assert row0["lag_24h"] == pytest.approx(244.0)
    assert row0["lag_48h"] == pytest.approx(220.0)
    assert row0["lag_168h"] == pytest.approx(100.0)

    # Shifted rolling stats MUST exclude current target (268.0)
    win24 = np.arange(244.0, 268.0, dtype=np.float64)  # 144..167 -> values 244..267
    win168 = np.arange(100.0, 268.0, dtype=np.float64)
    assert row0["rolling_mean_24h"] == pytest.approx(float(np.mean(win24)))
    assert row0["rolling_std_24h"] == pytest.approx(float(np.std(win24, ddof=1)))
    assert row0["rolling_min_24h"] == pytest.approx(244.0)
    assert row0["rolling_max_24h"] == pytest.approx(267.0)
    assert row0["rolling_mean_168h"] == pytest.approx(float(np.mean(win168)))
    assert row0["rolling_min_168h"] == pytest.approx(100.0)
    assert row0["rolling_max_168h"] == pytest.approx(267.0)

    # Mutating target at row 168 (268.0 -> 999999.0) must NOT change ANY feature at row 168
    mutated = hourly_df.copy()
    mutated.loc[168, "avg_power_kw"] = 999_999.0
    mutated.loc[168, "imputed_cell_count"] = 999
    feat_mut, _, _ = build_feature_dataframe(mutated, settings)
    pd.testing.assert_series_equal(
        feat_df.iloc[0][schema.feature_names],
        feat_mut.iloc[0][schema.feature_names],
    )


@pytest.mark.unit
def test_missing_timestamp_gap_prevents_shifted_wrong_lags(tmp_path) -> None:
    # Drop row 168 (2012-01-08 00:00:00); row 169+ must see NaN in 168h window until 168h later
    hourly_df = _hourly_fixture(periods=360, drop_index=168)
    settings = _test_settings(tmp_path, tmp_path / "unused.parquet")
    feat_df, _, stats = build_feature_dataframe(hourly_df, settings)

    # Because 2012-01-08 00:00 is missing, 2012-01-08 01:00 must be dropped rather than shifted
    assert pd.Timestamp("2012-01-08 01:00:00") not in set(feat_df["timestamp_start"])
    assert stats.dropped_insufficient_history_rows > 168
    assert stats.retained_rows > 0


@pytest.mark.unit
def test_insufficient_history_raise_policy_and_validation_errors(tmp_path) -> None:
    hourly_df = _hourly_fixture(periods=180)
    settings_raise = _test_settings(
        tmp_path, tmp_path / "unused.parquet", insufficient_policy="raise"
    )
    with pytest.raises(DataValidationError, match="sufficient historical context"):
        build_feature_dataframe(hourly_df, settings_raise)

    settings_drop = _test_settings(tmp_path, tmp_path / "unused.parquet")
    feat_df, schema, _ = build_feature_dataframe(hourly_df, settings_drop)
    validate_feature_frame(feat_df, schema)

    bad_df = feat_df.drop(columns=["lag_168h"])
    with pytest.raises(DataValidationError, match="Missing required feature"):
        validate_feature_frame(bad_df, schema)


@pytest.mark.unit
def test_training_inference_parity_and_chronological_splits(tmp_path) -> None:
    hourly_df = _hourly_fixture(periods=250)
    hourly_path = tmp_path / "hourly.parquet"
    hourly_df.to_parquet(hourly_path, index=False)

    settings = _test_settings(tmp_path, hourly_path)
    res1 = run_feature_pipeline(settings)
    res2 = run_feature_pipeline(settings)

    pd.testing.assert_frame_equal(res1.train_df, res2.train_df)
    pd.testing.assert_frame_equal(res1.validation_df, res2.validation_df)
    pd.testing.assert_frame_equal(res1.test_df, res2.test_df)

    # Strict chronological ordering across 70/15/15 splits
    assert res1.train_df["timestamp_start"].max() < res1.validation_df["timestamp_start"].min()
    assert res1.validation_df["timestamp_start"].max() < res1.test_df["timestamp_start"].min()

    # Scaling stats fitted ONLY on train_df
    assert res1.schema.training_feature_stats["lag_1h"].max == pytest.approx(
        float(res1.train_df["lag_1h"].max())
    )

    # Inference parity: predict first row of test_df using ONLY strictly prior hourly rows
    target_row = res1.test_df.iloc[0]
    target_ts = target_row["timestamp_start"]
    history_only = hourly_df.loc[hourly_df["timestamp_start"] < target_ts].copy()
    inf_row = build_inference_feature_row(history_only, target_ts, settings)

    for col in res1.schema.feature_names:
        assert inf_row[col].dtype == res1.train_df[col].dtype
        assert inf_row.iloc[0][col] == pytest.approx(target_row[col])

    # Insufficient history at inference time must fail explicitly
    with pytest.raises(DataValidationError, match="NaN or infinite"):
        build_inference_feature_row(history_only.iloc[-10:], target_ts, settings)

    assert build_features_main(["--config", str(tmp_path / "missing.yaml")]) == 1
