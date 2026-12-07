"""Unit tests for Module 03 data profiling, EDA metrics, and visualizations."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scripts.profile_dataset import main as profile_main

from gridsmart.exceptions import ConfigurationError
from gridsmart.ingestion.manifest import compute_sha256
from gridsmart.profiling.analyzer import (
    analyze_dst_anomalies,
    compute_customer_profiles,
    compute_dataset_overview,
    compute_global_statistics,
    compute_temporal_patterns,
    load_raw_dataframe,
)
from gridsmart.profiling.config import (
    CustomerSelectionRulesConfig,
    ProfilingInputConfig,
    ProfilingSettings,
    load_profiling_settings,
)
from gridsmart.profiling.pipeline import run_profiling_pipeline


def _build_synthetic_raw_csv(path: Path) -> None:
    """Create a synthetic semicolon + comma-decimal CSV exercising edge cases."""
    idx = pd.date_range("2012-03-24 00:00:00", "2012-10-30 00:00:00", freq="15min")
    rng = np.random.default_rng(42)

    # C1: healthy full-span customer
    c1 = 10.0 + 2.0 * np.sin(np.arange(len(idx)) / 10.0) + rng.normal(0, 0.2, len(idx))
    c1 = np.clip(c1, 1.0, None)
    # C2: late-start customer (leading zeros until 2012-06-01, healthy afterward)
    c2 = np.where(idx >= pd.Timestamp("2012-06-01 00:00:00"), 15.0, 0.0)
    # C3: customer with extended mid-span zero outage (>100 consecutive zeros)
    c3 = np.full(len(idx), 8.0)
    c3[1000:1150] = 0.0

    # Inject March DST drop (2012-03-25) and October DST spike (2012-10-28) for 01:00..01:45
    march_mask = (idx >= pd.Timestamp("2012-03-25 01:00:00")) & (
        idx <= pd.Timestamp("2012-03-25 01:45:00")
    )
    oct_mask = (idx >= pd.Timestamp("2012-10-28 01:00:00")) & (
        idx <= pd.Timestamp("2012-10-28 01:45:00")
    )
    c1[march_mask] = 0.0
    c3[march_mask] = 0.0
    c1[oct_mask] *= 2.0
    c3[oct_mask] *= 2.0

    df = pd.DataFrame({"C1": c1, "C2": c2, "C3": c3}, index=idx)
    df.to_csv(path, sep=";", decimal=",", date_format="%Y-%m-%d %H:%M:%S")


@pytest.mark.unit
def test_load_profiling_settings_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = load_profiling_settings(Path("configs/profiling.yaml"))
    assert settings.input.sampling_minutes == 15
    assert settings.input.decimal_separator == ","

    monkeypatch.setenv("GRIDSMART_PROFILING_REPORT_DIR", str(tmp_path / "rep"))
    overridden = load_profiling_settings(Path("configs/profiling.yaml"))
    assert overridden.outputs.report_dir == tmp_path / "rep"

    with pytest.raises(ConfigurationError, match="not found"):
        load_profiling_settings(tmp_path / "missing.yaml")

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("input:\n  sampling_minutes: [bad", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Invalid YAML"):
        load_profiling_settings(bad_yaml)


@pytest.mark.unit
def test_overview_detects_missing_duplicates_negatives_and_infs() -> None:
    idx = pd.to_datetime(
        [
            "2012-01-01 00:00:00",
            "2012-01-01 00:15:00",
            "2012-01-01 00:15:00",  # duplicate timestamp
            "2012-01-01 00:45:00",  # missing 00:30:00
        ]
    )
    df = pd.DataFrame(
        {
            "A": [1.0, 0.0, -2.0, np.nan],
            "B": [2.0, np.inf, 3.0, 4.0],
        },
        index=idx,
    )
    ov = compute_dataset_overview(df, sampling_minutes=15)
    assert ov.row_count == 4
    assert ov.customer_count == 2
    assert ov.duplicate_timestamp_count == 1
    assert ov.missing_timestamp_count == 1
    assert ov.missing_value_count == 1
    assert ov.zero_reading_count == 1
    assert ov.negative_reading_count == 1
    assert ov.infinite_value_count == 1

    gs = compute_global_statistics(df)
    assert gs.cell_min_kw == -2.0
    assert gs.cell_max_kw == 4.0


@pytest.mark.unit
def test_global_statistics_handles_all_nan_dataframe() -> None:
    idx = pd.date_range("2012-01-01", periods=2, freq="15min")
    df = pd.DataFrame({"A": [np.nan, np.nan]}, index=idx)
    gs = compute_global_statistics(df)
    assert gs.cell_mean_kw == 0.0
    assert gs.cell_max_kw == 0.0


@pytest.mark.unit
def test_customer_profiles_distinguish_leading_zeros_and_selection_rules() -> None:
    idx = pd.date_range("2012-01-01 00:00:00", "2012-01-10 23:45:00", freq="15min")
    c_good = np.full(len(idx), 5.0)
    c_good[0] = 6.0  # ensure std > 0
    c_late = np.where(idx >= pd.Timestamp("2012-01-05 00:00:00"), 10.0, 0.0)
    c_late[-1] = 12.0
    c_outage = np.full(len(idx), 7.0)
    c_outage[100:250] = 0.0  # 150 consecutive zeros during active span

    df = pd.DataFrame({"GOOD": c_good, "LATE": c_late, "OUTAGE": c_outage}, index=idx)
    rules = CustomerSelectionRulesConfig(
        max_first_nonzero_timestamp="2012-01-02 00:00:00",
        min_last_nonzero_timestamp="2012-01-10 00:00:00",
        max_active_zero_fraction=0.05,
        max_consecutive_active_zero_intervals=96,
        min_mean_kw=0.1,
        min_std_kw=0.01,
    )
    cp, counts = compute_customer_profiles(df, rules)
    assert counts["selected_all_rules"] == 1

    good_row = cp.loc[cp["customer_id"] == "GOOD"].iloc[0]
    late_row = cp.loc[cp["customer_id"] == "LATE"].iloc[0]
    outage_row = cp.loc[cp["customer_id"] == "OUTAGE"].iloc[0]

    assert bool(good_row["selected_for_community"]) is True
    assert good_row["rejection_reasons"] == ""

    assert bool(late_row["selected_for_community"]) is False
    assert "first_nonzero_after_cutoff" in late_row["rejection_reasons"]
    assert late_row["active_zero_count"] == 0
    assert late_row["leading_zero_intervals"] > 0

    assert bool(outage_row["selected_for_community"]) is False
    assert "consecutive_zero_streak_exceeded" in outage_row["rejection_reasons"]
    assert outage_row["max_consecutive_active_zeros"] == 150


@pytest.mark.unit
def test_dst_and_temporal_patterns_detection(tmp_path: Path) -> None:
    raw_csv = tmp_path / "synthetic.txt"
    _build_synthetic_raw_csv(raw_csv)
    df = load_raw_dataframe(ProfilingInputConfig(raw_file=raw_csv))

    dst_list, oct_df = analyze_dst_anomalies(df)
    assert len(dst_list) == 2
    march, october = dst_list[0], dst_list[1]
    assert march.transition_type == "spring_forward"
    assert march.ratio_to_surrounding is not None and march.ratio_to_surrounding < 0.1
    assert october.transition_type == "fall_back"
    assert october.ratio_to_surrounding is not None and october.ratio_to_surrounding > 1.5
    assert not oct_df.empty

    tp, daily, hourly = compute_temporal_patterns(df)
    assert len(tp.hourly_mean_kw) == 24
    assert len(tp.day_of_week_mean_kw) == 7
    assert not daily.empty
    assert not hourly.empty


@pytest.mark.unit
def test_run_profiling_pipeline_and_cli_leave_raw_untouched(tmp_path: Path) -> None:
    raw_csv = tmp_path / "raw_load.txt"
    _build_synthetic_raw_csv(raw_csv)
    before_sha = compute_sha256(raw_csv)

    base = load_profiling_settings(Path("configs/profiling.yaml"))
    settings: ProfilingSettings = base.model_copy(
        update={
            "input": base.input.model_copy(update={"raw_file": raw_csv}),
            "outputs": base.outputs.model_copy(
                update={
                    "report_dir": tmp_path / "reports" / "profiling",
                    "figures_dir": tmp_path / "reports" / "figures",
                    "log_file": tmp_path / "logs" / "profiling.jsonl",
                }
            ),
            "customer_selection": base.customer_selection.model_copy(
                update={
                    "max_first_nonzero_timestamp": "2012-03-25 00:00:00",
                    "min_last_nonzero_timestamp": "2012-10-29 00:00:00",
                }
            ),
        }
    )

    result = run_profiling_pipeline(settings)
    assert compute_sha256(raw_csv) == before_sha
    assert result.quality_report_path.exists()
    assert result.customer_profile_path.exists()
    assert result.customer_selection_path.exists()
    assert result.cleaning_rules_path.exists()
    assert len(result.figure_paths) == 7
    assert all(p.exists() and p.stat().st_size > 0 for p in result.figure_paths)

    report_json = json.loads(result.quality_report_path.read_text(encoding="utf-8"))
    assert report_json["customer_selection"]["selected_customer_ids"] == ["C1"]

    # CLI error handling tests
    assert profile_main(["--config", str(tmp_path / "missing.yaml")]) == 1

    cfg_missing_raw = tmp_path / "prof_missing_raw.yaml"
    cfg_missing_raw.write_text(
        f"input:\n  raw_file: {(tmp_path / 'nope.txt').as_posix()}\n"
        f"outputs:\n  log_file: {(tmp_path / 'logs' / 'err.jsonl').as_posix()}\n",
        encoding="utf-8",
    )
    assert profile_main(["--config", str(cfg_missing_raw)]) == 2
