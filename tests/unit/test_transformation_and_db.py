"""Unit tests for Module 05 hourly transformation, exports, Alembic DDL, and DB loader."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from scripts.load_to_postgres import main as load_db_main
from scripts.transform_dataset import main as transform_main
from sqlalchemy import create_engine, text

from gridsmart.db_models import SCHEMA_NAME, Base
from gridsmart.exceptions import ConfigurationError, DatabaseConnectionError, DataValidationError
from gridsmart.processing.db_loader import (
    load_from_report_files,
    load_processed_to_database,
    verify_file_to_db_consistency,
)
from gridsmart.processing.transform_config import (
    TransformationSettings,
    load_transformation_settings,
)
from gridsmart.processing.transformer import (
    run_transformation_pipeline,
    transform_to_hourly_community,
)


def _make_tx_settings(
    tmp_path: Path,
    cleaned_parquet: Path,
    profile_csv: Path,
    *,
    incomplete_policy: str = "flag_and_preserve",
) -> TransformationSettings:
    base = load_transformation_settings(Path("configs/transformation.yaml"))
    return base.model_copy(
        update={
            "input": base.input.model_copy(
                update={
                    "cleaned_parquet": cleaned_parquet,
                    "customer_profile_csv": profile_csv,
                    "cleaning_report_json": tmp_path / "missing_clean_rep.json",
                }
            ),
            "transformation": base.transformation.model_copy(
                update={"incomplete_hour_policy": incomplete_policy}
            ),
            "outputs": base.outputs.model_copy(
                update={
                    "processed_dir": tmp_path / "processed",
                    "report_dir": tmp_path / "reports" / "transformation",
                    "log_file": tmp_path / "logs" / "tx.jsonl",
                }
            ),
        }
    )


def _sample_cleaned_and_profile(
    tmp_path: Path, *, drop_last_two_intervals: bool = False
) -> tuple[Path, Path]:
    idx = pd.date_range("2012-01-01 00:15:00", "2012-01-01 02:00:00", freq="15min")
    if drop_last_two_intervals:
        idx = idx[:-2]  # Hour 01:00 has only 2 of 4 intervals (01:15, 01:30)

    c1 = np.full(len(idx), 10.0)
    c2 = np.full(len(idx), 20.0)
    # Vary first hour intervals to check avg, max, min, and energy conservation:
    # Hour 00:00 totals: [30, 50, 70, 50] => mean=50 kW, energy=50*0.25*4 = 50 kWh, peak=70, min=30
    c1[1] = 30.0
    c1[2] = 50.0
    c1[3] = 30.0

    cleaned_df = pd.DataFrame(
        {
            "C1": c1,
            "C2": c2,
            "audit_imputed_count": np.array([1 if i == 0 else 0 for i in range(len(idx))]),
            "audit_dst_adjusted": np.zeros(len(idx), dtype=bool),
            "audit_suspicious_spike_count": np.array([1 if i == 2 else 0 for i in range(len(idx))]),
        },
        index=idx,
    )
    cleaned_path = tmp_path / "cleaned.parquet"
    cleaned_df.to_parquet(cleaned_path, index=True)

    profile_df = pd.DataFrame(
        {
            "customer_id": ["C1", "C2", "EXCLUDED"],
            "selected_for_community": [True, True, False],
            "first_nonzero_timestamp": ["2012-01-01 00:15:00", "2012-01-01 00:15:00", ""],
            "last_nonzero_timestamp": ["2012-01-01 02:00:00", "2012-01-01 02:00:00", ""],
            "completeness_pct": [100.0, 100.0, 100.0],
            "active_zero_pct": [0.0, 0.0, 100.0],
            "mean_kw": [20.0, 20.0, 0.0],
            "max_kw": [50.0, 20.0, 0.0],
        }
    )
    profile_path = tmp_path / "profile.csv"
    profile_df.to_csv(profile_path, index=False)
    return cleaned_path, profile_path


@pytest.mark.unit
def test_load_transformation_settings_and_errors(tmp_path: Path) -> None:
    settings = load_transformation_settings(Path("configs/transformation.yaml"))
    assert settings.input.source_interval_minutes == 15
    assert settings.input.target_resolution_minutes == 60
    assert settings.transformation.source_timestamp_offset_minutes == -15

    with pytest.raises(ConfigurationError, match="not found"):
        load_transformation_settings(tmp_path / "missing.yaml")


@pytest.mark.unit
def test_hourly_aggregation_math_timestamp_alignment_and_exports(tmp_path: Path) -> None:
    cleaned_path, profile_path = _sample_cleaned_and_profile(tmp_path)
    settings = _make_tx_settings(tmp_path, cleaned_path, profile_path)
    res = run_transformation_pipeline(settings)

    hdf = res.hourly_df
    assert len(hdf) == 2
    assert hdf["timestamp_start"].dt.strftime("%Y-%m-%d %H:%M:%S").tolist() == [
        "2012-01-01 00:00:00",
        "2012-01-01 01:00:00",
    ]

    row0 = hdf.iloc[0]
    assert row0["avg_power_kw"] == pytest.approx(50.0)
    assert row0["energy_kwh"] == pytest.approx(50.0)
    assert row0["peak_15min_kw"] == pytest.approx(70.0)
    assert row0["min_15min_kw"] == pytest.approx(30.0)
    assert int(row0["customer_count"]) == 2
    assert int(row0["observed_intervals"]) == 4
    assert bool(row0["is_complete_hour"]) is True
    assert int(row0["imputed_cell_count"]) == 1
    assert int(row0["suspicious_spike_count"]) == 1

    row1 = hdf.iloc[1]
    assert row1["avg_power_kw"] == pytest.approx(30.0)
    assert row1["energy_kwh"] == pytest.approx(30.0)

    # Verify Parquet and CSV exports match identically
    csv_back = pd.read_csv(res.output_paths["hourly_csv"])
    parquet_back = pd.read_parquet(res.output_paths["hourly_parquet"])
    assert len(csv_back) == len(parquet_back) == 2
    assert np.allclose(csv_back["energy_kwh"], parquet_back["energy_kwh"])
    assert len(res.customers_df) == 2


@pytest.mark.unit
def test_incomplete_hour_flag_and_drop_policies(tmp_path: Path) -> None:
    cleaned_path, profile_path = _sample_cleaned_and_profile(tmp_path, drop_last_two_intervals=True)
    cleaned_df = pd.read_parquet(cleaned_path)
    profile_df = pd.read_csv(profile_path)

    s_flag = _make_tx_settings(
        tmp_path, cleaned_path, profile_path, incomplete_policy="flag_and_preserve"
    )
    hdf_flag, _, stats_flag = transform_to_hourly_community(cleaned_df, profile_df, s_flag)
    assert len(hdf_flag) == 2
    assert stats_flag["incomplete_hours_detected"] == 1
    incomplete = hdf_flag.iloc[1]
    assert int(incomplete["observed_intervals"]) == 2
    assert incomplete["completeness_ratio"] == pytest.approx(0.5)
    assert bool(incomplete["is_complete_hour"]) is False
    # Energy over 2 intervals of 30 kW = 30 * 0.25 * 2 = 15.0 kWh (not falsely scaled to 30 kWh)
    assert incomplete["avg_power_kw"] == pytest.approx(30.0)
    assert incomplete["energy_kwh"] == pytest.approx(15.0)

    s_drop = _make_tx_settings(
        tmp_path, cleaned_path, profile_path, incomplete_policy="drop_incomplete"
    )
    hdf_drop, _, stats_drop = transform_to_hourly_community(cleaned_df, profile_df, s_drop)
    assert len(hdf_drop) == 1
    assert stats_drop["incomplete_hours_detected"] == 1
    assert bool(hdf_drop.iloc[0]["is_complete_hour"]) is True


@pytest.mark.unit
def test_database_idempotent_loading_verification_and_constraints(tmp_path: Path) -> None:
    cleaned_path, profile_path = _sample_cleaned_and_profile(tmp_path)
    settings = _make_tx_settings(tmp_path, cleaned_path, profile_path)
    res = run_transformation_pipeline(settings)

    engine = create_engine("sqlite:///:memory:")
    with engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        Base.metadata.create_all(conn)

    # First load and second repeated load must both succeed with zero duplicates
    sum1 = load_from_report_files(engine, res.output_paths["report_json"])
    sum2 = load_from_report_files(engine, res.output_paths["report_json"])
    assert sum1.db_hourly_rows_verified == 2
    assert sum2.db_hourly_rows_verified == 2
    assert sum2.db_customers_verified == 2
    assert sum2.energy_kwh_diff < 1e-6

    # Mutate DB row to verify file-to-DB consistency check detects mismatch
    with engine.begin() as conn:
        conn.execute(text("UPDATE hourly_energy_readings SET energy_kwh = energy_kwh + 50.0"))
    with pytest.raises(DataValidationError, match="Energy sum mismatch"):
        verify_file_to_db_consistency(
            engine,
            dataset_id=str(res.dataset_metadata["dataset_id"]),
            hourly_df=res.hourly_df,
            customers_df=res.customers_df,
            quality_records=res.quality_records,
            expected_sha256=str(res.dataset_metadata["processed_file_sha256"]),
        )

    # Violating CHECK constraint (negative energy) must roll back transaction
    bad_hourly = res.hourly_df.copy()
    bad_hourly.loc[0, "energy_kwh"] = -1.0
    with pytest.raises(DatabaseConnectionError, match="Transactional load failed"):
        load_processed_to_database(
            engine,
            dataset_metadata=res.dataset_metadata,
            customers_df=res.customers_df,
            hourly_df=bad_hourly,
            quality_records=res.quality_records,
        )
    engine.dispose()


@pytest.mark.unit
def test_alembic_offline_ddl_and_cli_error_paths(tmp_path: Path) -> None:
    sql_buf = io.StringIO()
    cfg = Config("alembic.ini")
    cfg.output_buffer = sql_buf
    command.upgrade(cfg, "head", sql=True)
    ddl = sql_buf.getvalue()

    assert "CREATE SCHEMA IF NOT EXISTS gridsmart" in ddl
    assert "CREATE TABLE gridsmart.datasets" in ddl
    assert "CREATE TABLE gridsmart.customers" in ddl
    assert "CREATE TABLE gridsmart.hourly_energy_readings" in ddl
    assert "CREATE TABLE gridsmart.data_quality_records" in ddl

    assert transform_main(["--config", str(tmp_path / "missing.yaml")]) == 1
    assert load_db_main(["--transform-config", str(tmp_path / "missing.yaml")]) == 1
