"""Unit tests for Module 04 causal data cleaning, DST handling, and validation."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scripts.clean_dataset import main as clean_main

from gridsmart.exceptions import ConfigurationError, DataValidationError
from gridsmart.ingestion.manifest import compute_sha256
from gridsmart.processing.cleaner import run_cleaning_pipeline
from gridsmart.processing.config import CleaningSettings, load_cleaning_settings
from gridsmart.processing.pipeline import execute_cleaning_and_validation
from gridsmart.processing.validation import validate_cleaned_artifacts


def _write_profile_csv(path: Path, customer_ids: list[str]) -> None:
    df = pd.DataFrame(
        {
            "customer_id": customer_ids,
            "selected_for_community": [True] * len(customer_ids),
        }
    )
    df.to_csv(path, index=False)


def _make_settings(
    tmp_path: Path,
    raw_csv: Path,
    profile_csv: Path,
    *,
    start: str = "2012-01-01 00:00:00",
    end: str = "2012-01-02 23:45:00",
    train_end: str = "2012-01-01 23:45:00",
    duplicate_policy: str = "keep_first",
) -> CleaningSettings:
    base = load_cleaning_settings(Path("configs/cleaning.yaml"))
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
                update={"duplicate_timestamp_policy": duplicate_policy}
            ),
        }
    )


@pytest.mark.unit
def test_load_cleaning_settings_and_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load_cleaning_settings(Path("configs/cleaning.yaml"))
    assert settings.policies.duplicate_timestamp_policy == "keep_first"
    assert settings.dst.march_dst_years == [2012, 2013, 2014]

    monkeypatch.setenv("GRIDSMART_INTERIM_DIR", str(tmp_path / "custom_interim"))
    overridden = load_cleaning_settings(Path("configs/cleaning.yaml"))
    assert overridden.outputs.interim_dir == tmp_path / "custom_interim"

    with pytest.raises(ConfigurationError, match="not found"):
        load_cleaning_settings(tmp_path / "missing.yaml")

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("window:\n  start_timestamp: [bad", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Invalid YAML"):
        load_cleaning_settings(bad_yaml)


@pytest.mark.unit
def test_causal_imputation_never_leaks_future_values_and_quarantines_unimputable(
    tmp_path: Path,
) -> None:
    profile_csv = tmp_path / "profile.csv"
    _write_profile_csv(profile_csv, ["C1"])

    raw_csv = tmp_path / "raw.txt"
    # Row 0 has NaN (no past value -> quarantined); Row 2 has -5.0 (past=10.0, future=999.0)
    raw_csv.write_text(
        '"";"C1"\n'
        '"2012-01-01 00:00:00";\n'
        '"2012-01-01 00:15:00";10,0\n'
        '"2012-01-01 00:30:00";-5,0\n'
        '"2012-01-01 00:45:00";999,0\n',
        encoding="utf-8",
    )

    settings = _make_settings(
        tmp_path,
        raw_csv,
        profile_csv,
        start="2012-01-01 00:00:00",
        end="2012-01-01 00:45:00",
        train_end="2012-01-01 00:45:00",
    )
    artifacts = run_cleaning_pipeline(settings)
    validate_cleaned_artifacts(artifacts, allow_missing_timestamps=True)

    # Row 0 was unimputable -> quarantined
    assert len(artifacts.rejected_df) == 1
    assert artifacts.rejected_df.iloc[0]["stage"] == "causal_imputation"

    # Row at 00:30:00 must be imputed using past (10.0), NEVER future (999.0)
    ts_0030 = pd.Timestamp("2012-01-01 00:30:00")
    assert artifacts.cleaned_df.loc[ts_0030, "C1"] == pytest.approx(10.0)
    assert int(artifacts.cleaned_df.loc[ts_0030, "audit_imputed_count"]) == 1
    assert artifacts.reconciliation.quarantined_unimputable_rows == 1


@pytest.mark.unit
def test_spike_thresholds_fit_only_on_train_and_preserve_peaks(tmp_path: Path) -> None:
    profile_csv = tmp_path / "profile.csv"
    _write_profile_csv(profile_csv, ["C1"])

    idx = pd.date_range("2012-01-01 00:00:00", "2012-01-02 23:45:00", freq="15min")
    vals_a = np.full(len(idx), 20.0)
    vals_b = np.full(len(idx), 20.0)
    # Different extreme peaks strictly in eval region (> train_end)
    vals_a[-1] = 5000.0
    vals_b[-1] = 500000.0

    raw_a = tmp_path / "raw_a.txt"
    raw_b = tmp_path / "raw_b.txt"
    pd.DataFrame({"C1": vals_a}, index=idx).to_csv(
        raw_a, sep=";", decimal=",", date_format="%Y-%m-%d %H:%M:%S"
    )
    pd.DataFrame({"C1": vals_b}, index=idx).to_csv(
        raw_b, sep=";", decimal=",", date_format="%Y-%m-%d %H:%M:%S"
    )

    art_a = run_cleaning_pipeline(_make_settings(tmp_path, raw_a, profile_csv))
    art_b = run_cleaning_pipeline(_make_settings(tmp_path, raw_b, profile_csv))

    # Threshold fitted on <= train_end must be identical regardless of eval spike magnitude
    assert art_a.spike_thresholds == art_b.spike_thresholds
    # Spike must be flagged AND preserved intact
    assert art_a.cleaned_df.iloc[-1]["C1"] == pytest.approx(5000.0)
    assert int(art_a.cleaned_df.iloc[-1]["audit_suspicious_spike_count"]) == 1


@pytest.mark.unit
@pytest.mark.parametrize("policy", ["keep_first", "mean", "reject_all"])
def test_duplicate_invalid_ts_and_missing_gap_handling(tmp_path: Path, policy: str) -> None:
    profile_csv = tmp_path / "profile.csv"
    _write_profile_csv(profile_csv, ["C1"])

    raw_csv = tmp_path / "dirty.txt"
    # Out-of-order, invalid timestamp, duplicate at 00:15, missing 00:30
    raw_csv.write_text(
        '"";"C1"\n'
        '"2012-01-01 00:45:00";40,0\n'
        '"2012-01-01 00:15:00";20,0\n'
        '"bad-timestamp";99,0\n'
        '"2012-01-01 00:15:00";30,0\n'
        '"2012-01-01 00:00:00";10,0\n',
        encoding="utf-8",
    )

    settings = _make_settings(
        tmp_path,
        raw_csv,
        profile_csv,
        start="2012-01-01 00:00:00",
        end="2012-01-01 00:45:00",
        train_end="2012-01-01 00:45:00",
        duplicate_policy=policy,
    )
    res = execute_cleaning_and_validation(settings)
    df = res.artifacts.cleaned_df
    assert df.index.is_monotonic_increasing
    assert not df.index.duplicated().any()
    assert len(df) == 4  # 00:00, 00:15, 00:30 (reindexed+imputed), 00:45

    if policy == "keep_first":
        assert df.loc[pd.Timestamp("2012-01-01 00:15:00"), "C1"] == pytest.approx(20.0)
        assert res.artifacts.reconciliation.duplicate_rows_removed == 1
    elif policy == "mean":
        assert df.loc[pd.Timestamp("2012-01-01 00:15:00"), "C1"] == pytest.approx(25.0)
    else:
        # Both duplicate 00:15 rows rejected, then reindexed and causally imputed from 00:00 (10.0)
        assert df.loc[pd.Timestamp("2012-01-01 00:15:00"), "C1"] == pytest.approx(10.0)


@pytest.mark.unit
def test_dst_march_zero_imputation_and_october_halving(tmp_path: Path) -> None:
    profile_csv = tmp_path / "profile.csv"
    _write_profile_csv(profile_csv, ["C1"])

    idx = pd.date_range("2012-03-24 00:00:00", "2012-10-29 00:00:00", freq="15min")
    vals = np.full(len(idx), 50.0)
    march_mask = (idx >= pd.Timestamp("2012-03-25 01:00:00")) & (
        idx <= pd.Timestamp("2012-03-25 01:45:00")
    )
    oct_mask = (idx >= pd.Timestamp("2012-10-28 01:00:00")) & (
        idx <= pd.Timestamp("2012-10-28 01:45:00")
    )
    vals[march_mask] = 0.0
    vals[oct_mask] = 100.0  # 2x 50.0 baseline at 00:00-00:45

    raw_csv = tmp_path / "dst.txt"
    pd.DataFrame({"C1": vals}, index=idx).to_csv(
        raw_csv, sep=";", decimal=",", date_format="%Y-%m-%d %H:%M:%S"
    )

    settings = _make_settings(
        tmp_path,
        raw_csv,
        profile_csv,
        start="2012-03-24 00:00:00",
        end="2012-10-29 00:00:00",
        train_end="2012-06-01 00:00:00",
    )
    res = execute_cleaning_and_validation(settings)
    df = res.artifacts.cleaned_df

    # March DST zero drop must be causally imputed to ~50.0 and flagged
    assert df.loc[pd.Timestamp("2012-03-25 01:15:00"), "C1"] == pytest.approx(50.0)
    assert bool(df.loc[pd.Timestamp("2012-03-25 01:15:00"), "audit_dst_adjusted"]) is True

    # October DST doubled hour (100.0) must be halved to 50.0
    assert df.loc[pd.Timestamp("2012-10-28 01:15:00"), "C1"] == pytest.approx(50.0)
    assert bool(df.loc[pd.Timestamp("2012-10-28 01:15:00"), "audit_dst_adjusted"]) is True


@pytest.mark.unit
def test_validation_rejects_unresolved_invalid_values(tmp_path: Path) -> None:
    profile_csv = tmp_path / "profile.csv"
    _write_profile_csv(profile_csv, ["C1"])
    raw_csv = tmp_path / "ok.txt"
    raw_csv.write_text('"";"C1"\n"2012-01-01 00:00:00";10,0\n', encoding="utf-8")

    settings = _make_settings(
        tmp_path,
        raw_csv,
        profile_csv,
        start="2012-01-01 00:00:00",
        end="2012-01-01 00:00:00",
        train_end="2012-01-01 00:00:00",
    )
    artifacts = run_cleaning_pipeline(settings)
    artifacts.cleaned_df.iloc[0, 0] = -1.0
    with pytest.raises(DataValidationError, match="negative"):
        validate_cleaned_artifacts(artifacts)


@pytest.mark.unit
def test_cleaning_determinism_and_cli_paths(tmp_path: Path) -> None:
    profile_csv = tmp_path / "profile.csv"
    _write_profile_csv(profile_csv, ["C1"])
    raw_csv = tmp_path / "raw.txt"
    raw_csv.write_text(
        '"";"C1"\n"2012-01-01 00:00:00";10,0\n"2012-01-01 00:15:00";12,0\n',
        encoding="utf-8",
    )
    raw_sha = compute_sha256(raw_csv)
    settings = _make_settings(
        tmp_path,
        raw_csv,
        profile_csv,
        start="2012-01-01 00:00:00",
        end="2012-01-01 00:15:00",
        train_end="2012-01-01 00:15:00",
    )

    first = execute_cleaning_and_validation(settings)
    second = execute_cleaning_and_validation(settings)
    pd.testing.assert_frame_equal(first.artifacts.cleaned_df, second.artifacts.cleaned_df)
    assert compute_sha256(raw_csv) == raw_sha

    assert clean_main(["--config", str(tmp_path / "missing.yaml")]) == 1
