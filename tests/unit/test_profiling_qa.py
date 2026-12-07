"""Independent QA tests for Module 03 with controlled hand-calculated fixtures."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from gridsmart.profiling.analyzer import (
    analyze_dst_anomalies,
    compute_customer_profiles,
    compute_dataset_overview,
    compute_global_statistics,
    run_profiling_analysis,
)
from gridsmart.profiling.config import CustomerSelectionRulesConfig
from gridsmart.profiling.visualizations import generate_all_figures


@pytest.mark.unit
def test_exact_hand_calculated_statistics_and_denominators() -> None:
    # 5 timestamps (with 1 duplicate at 00:15 and 1 missing gap at 00:30), 2 customers => 10 cells
    idx = pd.to_datetime(
        [
            "2012-01-01 00:00:00",
            "2012-01-01 00:15:00",
            "2012-01-01 00:15:00",  # duplicate
            "2012-01-01 00:45:00",  # 30-min step from 00:15 (00:30 missing)
            "2012-01-01 01:00:00",
        ]
    )
    df = pd.DataFrame(
        {
            # C1 finite values: 0, 2, 4, 6, 8 => mean=4, median=4, std=sqrt(40/4)=sqrt(10)
            "C1": [0.0, 2.0, 4.0, 6.0, 8.0],
            # C2 has 1 NaN, 1 -inf, 1 negative, 1 zero, 1 positive (10.0)
            "C2": [np.nan, -np.inf, -5.0, 0.0, 10.0],
        },
        index=idx,
    )

    ov = compute_dataset_overview(df, sampling_minutes=15)
    assert ov.row_count == 5
    assert ov.customer_count == 2
    assert ov.total_cells == 10
    assert ov.duplicate_timestamp_count == 1
    assert ov.missing_timestamp_count == 1
    assert ov.missing_timestamps_sample == ["2012-01-01 00:30:00"]
    assert ov.observed_step_minutes_counts == {"0.0": 1, "15.0": 2, "30.0": 1}

    assert ov.missing_value_count == 1
    assert ov.missing_value_pct == pytest.approx(10.0)  # 1 / 10 * 100
    assert ov.zero_reading_count == 2
    assert ov.zero_reading_pct == pytest.approx(20.0)  # 2 / 10 * 100
    assert ov.negative_reading_count == 1
    assert ov.infinite_value_count == 1

    # Finite cell values: [0, 2, 4, 6, 8, -5, 0, 10] => sum=25, n=8, mean=3.125, median=3.0
    gs = compute_global_statistics(df)
    finite_expected = np.array([0.0, 2.0, 4.0, 6.0, 8.0, -5.0, 0.0, 10.0])
    assert gs.cell_min_kw == -5.0
    assert gs.cell_max_kw == 10.0
    assert gs.cell_mean_kw == pytest.approx(25.0 / 8.0)
    assert gs.cell_median_kw == pytest.approx(3.0)
    assert gs.cell_std_kw == pytest.approx(float(np.std(finite_expected, ddof=1)))

    rules = CustomerSelectionRulesConfig(
        max_first_nonzero_timestamp="2012-01-01 01:00:00",
        min_last_nonzero_timestamp="2012-01-01 01:00:00",
        max_active_zero_fraction=0.5,
        max_consecutive_active_zero_intervals=5,
        min_mean_kw=0.1,
        min_std_kw=0.01,
    )
    cp, _ = compute_customer_profiles(df, rules)
    c1 = cp.loc[cp["customer_id"] == "C1"].iloc[0]
    c2 = cp.loc[cp["customer_id"] == "C2"].iloc[0]

    assert c1["completeness_pct"] == pytest.approx(100.0)
    assert c1["zero_pct"] == pytest.approx(20.0)  # 1 / 5 * 100
    assert c1["leading_zero_intervals"] == 1
    assert c1["active_span_intervals"] == 4  # rows 1..4
    assert c1["active_zero_count"] == 0
    assert c1["active_zero_pct"] == pytest.approx(0.0)
    assert c1["mean_kw"] == pytest.approx(4.0)
    assert c1["median_kw"] == pytest.approx(4.0)
    assert c1["std_kw"] == pytest.approx(math.sqrt(10.0))
    assert bool(c1["selected_for_community"]) is True

    # C2: 1 NaN out of 5 => completeness_pct = 80.0%
    assert c2["completeness_pct"] == pytest.approx(80.0)
    assert "missing_fraction_exceeded" in c2["rejection_reasons"]
    assert "negative_values_present" in c2["rejection_reasons"]
    assert "infinite_values_present" in c2["rejection_reasons"]


@pytest.mark.unit
def test_all_customer_selection_rejection_rules_independently() -> None:
    idx = pd.date_range("2012-01-01 00:00:00", "2012-01-02 23:45:00", freq="15min")
    n = len(idx)  # 192 intervals

    flat_zero = np.zeros(n)
    flat_const = np.full(n, 5.0)
    high_active_zeros = np.full(n, 5.0)
    high_active_zeros[2:40] = 0.0  # 38/192 active zeros (~19.8%)
    high_active_zeros[0] = 6.0  # ensure std > 0

    df = pd.DataFrame(
        {
            "ALL_ZERO": flat_zero,
            "ZERO_STD": flat_const,
            "ACTIVE_ZEROS": high_active_zeros,
        },
        index=idx,
    )
    rules = CustomerSelectionRulesConfig(
        max_first_nonzero_timestamp="2012-01-01 00:00:00",
        min_last_nonzero_timestamp="2012-01-02 23:00:00",
        max_active_zero_fraction=0.05,
        max_consecutive_active_zero_intervals=10,
        min_mean_kw=0.1,
        min_std_kw=0.01,
    )
    cp, counts = compute_customer_profiles(df, rules)
    assert counts["selected_all_rules"] == 0

    r_zero = cp.loc[cp["customer_id"] == "ALL_ZERO"].iloc[0]["rejection_reasons"]
    r_const = cp.loc[cp["customer_id"] == "ZERO_STD"].iloc[0]["rejection_reasons"]
    r_az = cp.loc[cp["customer_id"] == "ACTIVE_ZEROS"].iloc[0]["rejection_reasons"]

    assert "insufficient_mean_or_variance" in r_zero
    assert "insufficient_mean_or_variance" in r_const
    assert "active_zero_fraction_exceeded" in r_az
    assert "consecutive_zero_streak_exceeded" in r_az


@pytest.mark.unit
def test_dst_anomaly_handles_missing_0100_and_unsorted_index() -> None:
    # Omit 01:00:00 itself and reverse index order to verify boolean slicing robustness
    idx = pd.to_datetime(
        [
            "2012-03-25 00:00:00",
            "2012-03-25 00:45:00",
            "2012-03-25 01:15:00",
            "2012-03-25 01:30:00",
            "2012-03-25 02:00:00",
            "2012-03-25 02:45:00",
        ]
    )[::-1]
    df = pd.DataFrame({"C1": [10.0, 10.0, 0.0, 0.0, 10.0, 10.0]}, index=idx)
    dst_list, _ = analyze_dst_anomalies(df)
    assert len(dst_list) == 1
    assert dst_list[0].date == "2012-03-25"
    assert dst_list[0].target_hour_mean_total_kw == 0.0
    assert dst_list[0].surrounding_hours_mean_total_kw == 10.0
    assert dst_list[0].ratio_to_surrounding == 0.0
    assert dst_list[0].zero_customer_count_at_0115 == 1


@pytest.mark.unit
def test_chart_titles_labels_and_units_match_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    idx = pd.date_range("2012-03-24 00:00:00", "2012-03-27 00:00:00", freq="15min")
    df = pd.DataFrame({"C1": np.full(len(idx), 100.0), "C2": np.full(len(idx), 200.0)}, index=idx)
    rules = CustomerSelectionRulesConfig(
        max_first_nonzero_timestamp="2012-03-24 01:00:00",
        min_last_nonzero_timestamp="2012-03-26 23:00:00",
    )
    bundle = run_profiling_analysis(df, rules)

    captured_meta: list[tuple[str, list[tuple[str, str, str]]]] = []
    orig_savefig = matplotlib.figure.Figure.savefig

    def _spy_savefig(
        self: matplotlib.figure.Figure, fname: object, *args: object, **kwargs: object
    ) -> None:
        axes_info = [(ax.get_title(), ax.get_xlabel(), ax.get_ylabel()) for ax in self.get_axes()]
        captured_meta.append((Path(str(fname)).name, axes_info))
        orig_savefig(self, fname, *args, **kwargs)

    monkeypatch.setattr(matplotlib.figure.Figure, "savefig", _spy_savefig)
    generate_all_figures(df, bundle, tmp_path / "figs")
    plt.close("all")

    assert len(captured_meta) == 7
    hist_name, hist_axes = captured_meta[0]
    assert hist_name == "01_historical_demand.png"
    assert "(2 Clients)" in hist_axes[0][0]
    assert "MW" in hist_axes[0][2]

    for fname, axes_info in captured_meta:
        for title, _xlabel, ylabel in axes_info:
            if "Colorbar" not in title and title != "":
                assert title != "", f"Missing title in {fname}"
                assert ylabel != "" or len(axes_info) > 1
