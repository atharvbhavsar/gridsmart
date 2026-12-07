"""Independent QA tests for Module 06 mathematical correctness and anti-leakage."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridsmart.features.builder import (
    build_feature_dataframe,
    build_inference_feature_row,
    fit_training_statistics,
)
from gridsmart.features.config import FeatureSettings, load_feature_settings
from gridsmart.features.pipeline import run_feature_pipeline


def _make_known_hourly(periods: int = 220, *, drop_ts: str | None = None) -> pd.DataFrame:
    idx = pd.date_range("2012-01-01 00:00:00", periods=periods, freq="1h")
    vals = 1000.0 + 10.0 * np.arange(periods, dtype=np.float64)
    df = pd.DataFrame(
        {
            "timestamp_start": idx,
            "avg_power_kw": vals,
            "is_complete_hour": [True] * periods,
            "completeness_ratio": [1.0] * periods,
            "imputed_cell_count": [0] * periods,
            "dst_adjusted_intervals": [0] * periods,
        }
    )
    if drop_ts is not None:
        df = df.loc[df["timestamp_start"] != pd.Timestamp(drop_ts)].reset_index(drop=True)
    return df


def _qa_feature_settings(
    tmp_path,
    hourly_parquet,
    *,
    lags: list[int] | None = None,
    rolling: list[int] | None = None,
) -> FeatureSettings:
    base = load_feature_settings("configs/features.yaml")
    return base.model_copy(
        update={
            "input": base.input.model_copy(update={"hourly_parquet": hourly_parquet}),
            "features": base.features.model_copy(
                update={
                    "lag_hours": lags if lags is not None else [1, 2, 24, 48, 168],
                    "rolling_windows_hours": rolling if rolling is not None else [24, 168],
                }
            ),
            "outputs": base.outputs.model_copy(
                update={
                    "processed_dir": tmp_path / "processed",
                    "report_dir": tmp_path / "reports",
                    "log_file": tmp_path / "logs" / "feat.jsonl",
                }
            ),
        }
    )


@pytest.mark.unit
def test_lags_rolling_calendar_and_cyclical_ranges_exact(tmp_path) -> None:
    hourly_df = _make_known_hourly(periods=200)
    settings = _qa_feature_settings(tmp_path, tmp_path / "unused.parquet")
    feat_df, schema, _ = build_feature_dataframe(hourly_df, settings)

    # Verify schema names & dtypes match actual DataFrame columns
    for spec in schema.features:
        assert spec.name in feat_df.columns
        assert str(feat_df[spec.name].dtype) == spec.dtype

    # Cyclical bounds [-1, 1] across all rows
    for cyc_col in ("hour_sin", "hour_cos", "dow_sin", "dow_cos"):
        assert (feat_df[cyc_col] >= -1.0 - 1e-12).all()
        assert (feat_df[cyc_col] <= 1.0 + 1e-12).all()

    # Check row at 2012-01-08 06:00:00 (idx 174 -> val = 1000 + 1740 = 2740.0)
    row = feat_df.loc[feat_df["timestamp_start"] == pd.Timestamp("2012-01-08 06:00:00")].iloc[0]
    assert int(row["hour_of_day"]) == 6
    assert int(row["day_of_week"]) == 6  # Sunday
    assert int(row["month"]) == 1
    assert int(row["is_weekend"]) == 1
    assert row["hour_sin"] == pytest.approx(1.0)
    assert row["hour_cos"] == pytest.approx(0.0, abs=1e-12)

    assert row["lag_1h"] == pytest.approx(2730.0)
    assert row["lag_24h"] == pytest.approx(2500.0)
    assert row["lag_168h"] == pytest.approx(1060.0)

    # Shifted rolling mean excludes target 2740.0: mean of [2500, 2510, ..., 2730] = 2615.0
    assert row["rolling_mean_24h"] == pytest.approx(2615.0)


@pytest.mark.unit
def test_timestamp_gap_leaves_exact_missing_lag_as_nan_not_wrong_hour(tmp_path) -> None:
    # Drop 2012-01-01 01:00:00; inspect 2012-01-01 03:00:00 with lags=[1, 2]
    hourly_df = _make_known_hourly(periods=10, drop_ts="2012-01-01 01:00:00")
    settings = _qa_feature_settings(tmp_path, tmp_path / "unused.parquet", lags=[1, 2], rolling=[1])

    feat_raw, _, _ = build_feature_dataframe(hourly_df, settings, drop_insufficient_history=False)
    row_03 = feat_raw.loc[feat_raw["timestamp_start"] == pd.Timestamp("2012-01-01 03:00:00")].iloc[
        0
    ]

    # t - 1h (02:00) exists = 1020.0; t - 2h (01:00) is MISSING -> lag_2h MUST be NaN
    assert row_03["lag_1h"] == pytest.approx(1020.0)
    assert np.isnan(row_03["lag_2h"])


@pytest.mark.unit
def test_changing_future_demand_leaves_all_earlier_features_unchanged(tmp_path) -> None:
    hourly_a = _make_known_hourly(periods=240)
    hourly_b = hourly_a.copy()

    cutoff = pd.Timestamp("2012-01-09 12:00:00")
    future_mask = hourly_b["timestamp_start"] > cutoff
    hourly_b.loc[future_mask, "avg_power_kw"] = 9_999_999.0
    hourly_b.loc[future_mask, "imputed_cell_count"] = 500
    hourly_b.loc[future_mask, "is_complete_hour"] = False

    settings = _qa_feature_settings(tmp_path, tmp_path / "unused.parquet")
    feat_a, schema, _ = build_feature_dataframe(hourly_a, settings)
    feat_b, _, _ = build_feature_dataframe(hourly_b, settings)

    pre_a = feat_a.loc[feat_a["timestamp_start"] <= cutoff].reset_index(drop=True)
    pre_b = feat_b.loc[feat_b["timestamp_start"] <= cutoff].reset_index(drop=True)
    pd.testing.assert_frame_equal(pre_a, pre_b)

    # Even AT cutoff itself, mutating target AT cutoff must not alter features AT cutoff
    hourly_c = hourly_a.copy()
    hourly_c.loc[hourly_c["timestamp_start"] == cutoff, "avg_power_kw"] = 8_888_888.0
    feat_c, _, _ = build_feature_dataframe(hourly_c, settings)
    row_a = feat_a.loc[feat_a["timestamp_start"] == cutoff, schema.feature_names].iloc[0]
    row_c = feat_c.loc[feat_c["timestamp_start"] == cutoff, schema.feature_names].iloc[0]
    pd.testing.assert_series_equal(row_a, row_c)


@pytest.mark.unit
def test_held_out_test_set_never_used_in_preprocessing_or_feature_selection(tmp_path) -> None:
    hourly_a = _make_known_hourly(periods=300)
    hourly_b = hourly_a.copy()

    # 168 warm-up dropped => 132 valid rows (168..299): train=168..259, val=260..278, test=279..299
    # Mutate ONLY rows >= 280 (strictly inside held-out test period)
    hourly_b.loc[280:, "avg_power_kw"] = 5_000_000.0

    path_a = tmp_path / "a.parquet"
    path_b = tmp_path / "b.parquet"
    hourly_a.to_parquet(path_a, index=False)
    hourly_b.to_parquet(path_b, index=False)

    res_a = run_feature_pipeline(_qa_feature_settings(tmp_path / "ra", path_a))
    res_b = run_feature_pipeline(_qa_feature_settings(tmp_path / "rb", path_b))

    # Training & validation splits and fitted training_feature_stats must be identical
    pd.testing.assert_frame_equal(res_a.train_df, res_b.train_df)
    pd.testing.assert_frame_equal(res_a.validation_df, res_b.validation_df)
    assert res_a.schema.feature_names == res_b.schema.feature_names
    assert res_a.schema.training_feature_stats == res_b.schema.training_feature_stats

    # Confirm training_feature_stats matches fit_training_statistics(train_df)
    recomputed = fit_training_statistics(res_a.train_df, res_a.schema.features)
    assert res_a.schema.training_feature_stats == recomputed

    # Confirm inference row matches test_df row 0 using strictly prior history
    t0 = res_a.test_df.iloc[0]["timestamp_start"]
    inf_row = build_inference_feature_row(
        hourly_a.loc[hourly_a["timestamp_start"] < t0],
        t0,
        _qa_feature_settings(tmp_path / "ra", path_a),
    )
    for col in res_a.schema.feature_names:
        assert inf_row.iloc[0][col] == pytest.approx(res_a.test_df.iloc[0][col])


@pytest.mark.unit
def test_24h_partition_alignment_and_cross_partition_historical_lags(tmp_path) -> None:
    # 168 warm-up + 10 complete 24h days (240h) = 408h total
    hourly_df = _make_known_hourly(periods=168 + 240)
    hourly_path = tmp_path / "hourly_10d.parquet"
    hourly_df.to_parquet(hourly_path, index=False)

    res = run_feature_pipeline(_qa_feature_settings(tmp_path, hourly_path))
    assert len(res.train_df) % 24 == 0
    assert len(res.validation_df) % 24 == 0
    assert len(res.test_df) % 24 == 0
    assert res.splits[2].held_out_for_final_evaluation_only is True

    # Every partition must start at 00:00 and end at 23:00
    for split_df in (res.train_df, res.validation_df, res.test_df):
        assert split_df["timestamp_start"].iloc[0].hour == 0
        assert split_df["timestamp_start"].iloc[-1].hour == 23

    # Validation row 0 uses lag_1h and lag_168h from earlier training partition
    val_row0 = res.validation_df.iloc[0]
    assert val_row0["lag_1h"] == pytest.approx(res.train_df.iloc[-1]["avg_power_kw"])
    assert val_row0["lag_24h"] == pytest.approx(res.train_df.iloc[-24]["avg_power_kw"])

    # Test row 0 uses lag_1h and lag_24h from earlier validation partition
    test_row0 = res.test_df.iloc[0]
    assert test_row0["lag_1h"] == pytest.approx(res.validation_df.iloc[-1]["avg_power_kw"])
    assert test_row0["lag_24h"] == pytest.approx(res.validation_df.iloc[-24]["avg_power_kw"])
