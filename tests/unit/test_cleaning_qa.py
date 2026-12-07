"""Independent QA tests for Module 04 covering leakage, edge cases, and reconciliation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridsmart.ingestion.manifest import compute_sha256
from gridsmart.processing.cleaner import run_cleaning_pipeline
from gridsmart.processing.config import CleaningSettings, load_cleaning_settings
from gridsmart.processing.pipeline import execute_cleaning_and_validation
from gridsmart.processing.validation import validate_cleaned_artifacts


def _qa_settings(
    tmp_path,
    raw_csv,
    profile_csv,
    *,
    start: str,
    end: str,
    train_end: str,
    dup_policy: str = "keep_first",
    max_ffill: int = 2,
    daily_lag: int = 4,
    seasonal_lag: int = 8,
) -> CleaningSettings:
    base = load_cleaning_settings("configs/cleaning.yaml")
    return base.model_copy(
        update={
            "input": base.input.model_copy(
                update={"raw_file": raw_csv, "customer_profile_file": profile_csv}
            ),
            "outputs": base.outputs.model_copy(
                update={
                    "interim_dir": tmp_path / "interim",
                    "report_dir": tmp_path / "reports" / "cleaning",
                    "log_file": tmp_path / "logs" / "cleaning.jsonl",
                }
            ),
            "window": base.window.model_copy(
                update={
                    "start_timestamp": start,
                    "end_timestamp": end,
                    "train_end_timestamp": train_end,
                }
            ),
            "policies": base.policies.model_copy(
                update={
                    "duplicate_timestamp_policy": dup_policy,
                    "max_causal_ffill_steps": max_ffill,
                    "fallback_daily_lag_steps": daily_lag,
                    "seasonal_lag_steps": seasonal_lag,
                }
            ),
        }
    )


@pytest.mark.unit
def test_consecutive_missing_respects_max_ffill_and_uses_causal_lag_fallback(tmp_path) -> None:
    profile = tmp_path / "profile.csv"
    pd.DataFrame(
        {"customer_id": ["ACTIVE", "INACTIVE"], "selected_for_community": [True, False]}
    ).to_csv(profile, index=False)

    # 12 intervals at 15min; max_ffill=2, daily_lag=4, seasonal_lag=8
    idx = pd.date_range("2012-01-01 00:00:00", periods=12, freq="15min")
    active_vals = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, np.nan, np.nan, np.nan, 0.0, 80.0, 90.0]
    inactive_vals = [0.0] * 12

    raw = tmp_path / "raw.txt"
    pd.DataFrame({"ACTIVE": active_vals, "INACTIVE": inactive_vals}, index=idx).to_csv(
        raw, sep=";", decimal=",", date_format="%Y-%m-%d %H:%M:%S"
    )

    settings = _qa_settings(
        tmp_path,
        raw,
        profile,
        start="2012-01-01 00:00:00",
        end="2012-01-01 02:45:00",
        train_end="2012-01-01 02:45:00",
        max_ffill=2,
        daily_lag=4,
        seasonal_lag=8,
    )
    res = execute_cleaning_and_validation(settings)
    df = res.artifacts.cleaned_df

    # Inactive customer excluded; valid zero at row 9 preserved intact
    assert "INACTIVE" not in df.columns
    assert res.artifacts.reconciliation.excluded_customers_count == 1
    assert df.iloc[9]["ACTIVE"] == pytest.approx(0.0)

    # Row 6 (gap 1 <= 2) -> ffill lag 1 (60.0); Row 7 (gap 2 <= 2) -> ffill lag 2 (60.0)
    assert df.iloc[6]["ACTIVE"] == pytest.approx(60.0)
    assert df.iloc[7]["ACTIVE"] == pytest.approx(60.0)
    # Row 8 (gap 3 > max_ffill=2) -> must NOT infinitely ffill 60.0; uses seasonal lag 8 (10.0)
    assert df.iloc[8]["ACTIVE"] == pytest.approx(10.0)
    assert int(df.iloc[8]["audit_imputed_count"]) == 1

    # Verify operation log recorded exact method
    ops = res.artifacts.operations_df
    imputed_ops = ops[ops["is_imputed"]]
    assert len(imputed_ops) == 3
    assert "imputed_causal_seasonal_lag_8" in imputed_ops["operation_type"].tolist()


@pytest.mark.unit
def test_reject_all_conflicting_duplicates_reconciles_exact_removed_count(tmp_path) -> None:
    profile = tmp_path / "profile.csv"
    pd.DataFrame({"customer_id": ["C1"], "selected_for_community": [True]}).to_csv(
        profile, index=False
    )

    raw = tmp_path / "dups.txt"
    raw.write_text(
        '"";"C1"\n'
        '"2012-01-01 00:00:00";10,0\n'
        '"2012-01-01 00:15:00";20,0\n'
        '"2012-01-01 00:15:00";99,0\n'  # conflicting duplicate
        '"2012-01-01 00:30:00";30,0\n',
        encoding="utf-8",
    )

    settings = _qa_settings(
        tmp_path,
        raw,
        profile,
        start="2012-01-01 00:00:00",
        end="2012-01-01 00:30:00",
        train_end="2012-01-01 00:30:00",
        dup_policy="reject_all",
    )
    res = execute_cleaning_and_validation(settings)
    rec = res.artifacts.reconciliation
    assert rec.raw_rows_total == 4
    assert rec.duplicate_rows_removed == 2
    assert rec.accepted_existing_rows == 2
    assert rec.reindexed_missing_rows_added == 1
    assert rec.final_accepted_rows == 3
    # Reconciliation: raw_rows == accepted_existing + duplicates + pre/post/invalid/quarantined
    assert (
        rec.accepted_existing_rows
        + rec.duplicate_rows_removed
        + rec.pre_window_excluded_rows
        + rec.post_window_excluded_rows
        + rec.invalid_timestamp_rows_quarantined
        + rec.quarantined_unimputable_rows
    ) == rec.raw_rows_total
    assert len(res.artifacts.rejected_df) == 2


@pytest.mark.unit
def test_no_future_data_leakage_across_entire_causal_cleaning_pipeline(tmp_path) -> None:
    profile = tmp_path / "profile.csv"
    pd.DataFrame({"customer_id": ["C1"], "selected_for_community": [True]}).to_csv(
        profile, index=False
    )

    idx = pd.date_range("2012-01-01 00:00:00", "2012-01-04 23:45:00", freq="15min")
    rng = np.random.default_rng(7)
    base_vals = 50.0 + rng.normal(0.0, 2.0, size=len(idx))
    # Inject invalid values in first 2 days (causal region <= 2012-01-02 23:45)
    base_vals[10] = -10.0
    base_vals[25] = np.inf
    base_vals[40] = np.nan

    vals_a = base_vals.copy()
    vals_b = base_vals.copy()

    # Mutate ONLY future evaluation rows (> train_end = 2012-01-02 23:45:00) drastically
    split_pos = int(np.sum(idx <= pd.Timestamp("2012-01-02 23:45:00")))
    vals_b[split_pos:] = 999_999.0
    vals_b[split_pos + 5] = np.nan
    vals_b[split_pos + 10] = -999.0

    raw_a = tmp_path / "raw_a.txt"
    raw_b = tmp_path / "raw_b.txt"
    pd.DataFrame({"C1": vals_a}, index=idx).to_csv(
        raw_a, sep=";", decimal=",", date_format="%Y-%m-%d %H:%M:%S"
    )
    pd.DataFrame({"C1": vals_b}, index=idx).to_csv(
        raw_b, sep=";", decimal=",", date_format="%Y-%m-%d %H:%M:%S"
    )

    set_a = _qa_settings(
        tmp_path / "a",
        raw_a,
        profile,
        start="2012-01-01 00:00:00",
        end="2012-01-04 23:45:00",
        train_end="2012-01-02 23:45:00",
    )
    set_b = _qa_settings(
        tmp_path / "b",
        raw_b,
        profile,
        start="2012-01-01 00:00:00",
        end="2012-01-04 23:45:00",
        train_end="2012-01-02 23:45:00",
    )

    art_a = run_cleaning_pipeline(set_a)
    art_b = run_cleaning_pipeline(set_b)

    # Every single cleaned value and audit flag in <= 2012-01-02 23:45 must be identical
    pd.testing.assert_frame_equal(
        art_a.cleaned_df.iloc[:split_pos],
        art_b.cleaned_df.iloc[:split_pos],
    )
    assert art_a.spike_thresholds == art_b.spike_thresholds


@pytest.mark.unit
def test_legitimate_peaks_not_flagged_while_suspicious_spikes_flagged_and_preserved(
    tmp_path,
) -> None:
    profile = tmp_path / "profile.csv"
    pd.DataFrame({"customer_id": ["C1"], "selected_for_community": [True]}).to_csv(
        profile, index=False
    )

    idx = pd.date_range("2012-01-01 00:00:00", "2012-01-02 23:45:00", freq="15min")
    vals = np.full(len(idx), 100.0)
    # Normal daytime peaks in train (120.0) and eval (125.0) should NOT be flagged
    vals[20] = 120.0
    vals[-10] = 125.0
    # Extreme suspicious spike in eval (5000.0) should be flagged AND preserved
    vals[-1] = 5000.0

    raw = tmp_path / "peaks.txt"
    pd.DataFrame({"C1": vals}, index=idx).to_csv(
        raw, sep=";", decimal=",", date_format="%Y-%m-%d %H:%M:%S"
    )
    raw_sha = compute_sha256(raw)

    settings = _qa_settings(
        tmp_path,
        raw,
        profile,
        start="2012-01-01 00:00:00",
        end="2012-01-02 23:45:00",
        train_end="2012-01-01 23:45:00",
    )
    res1 = execute_cleaning_and_validation(settings)
    res2 = execute_cleaning_and_validation(settings)

    pd.testing.assert_frame_equal(res1.artifacts.cleaned_df, res2.artifacts.cleaned_df)
    pd.testing.assert_frame_equal(res1.artifacts.operations_df, res2.artifacts.operations_df)
    assert compute_sha256(raw) == raw_sha

    df = res1.artifacts.cleaned_df
    assert df.iloc[-10]["C1"] == pytest.approx(125.0)
    assert int(df.iloc[-10]["audit_suspicious_spike_count"]) == 0
    assert df.iloc[-1]["C1"] == pytest.approx(5000.0)
    assert int(df.iloc[-1]["audit_suspicious_spike_count"]) == 1
    assert res1.artifacts.reconciliation.flagged_spike_cells_count == 1
    validate_cleaned_artifacts(res1.artifacts)
