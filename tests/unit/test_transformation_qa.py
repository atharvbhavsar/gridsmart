"""Independent QA tests for Module 05 calculations, constraints, and DB reconciliation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.exc import IntegrityError

from gridsmart.db_models import (
    SCHEMA_NAME,
    Base,
    CustomerRecord,
    DatasetRecord,
    HourlyEnergyReading,
)
from gridsmart.exceptions import DatabaseConnectionError, DataValidationError, ProcessingError
from gridsmart.processing.db_loader import (
    load_processed_to_database,
    verify_file_to_db_consistency,
)
from gridsmart.processing.transform_config import load_transformation_settings
from gridsmart.processing.transformer import (
    compute_customer_population_hash,
    run_transformation_pipeline,
    transform_to_hourly_community,
)


def _sqlite_fk_engine():
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    with engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        Base.metadata.create_all(conn)
    return engine


def _build_profile(cids: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": cids,
            "selected_for_community": [True] * len(cids),
            "first_nonzero_timestamp": ["2012-01-01 00:15:00"] * len(cids),
            "last_nonzero_timestamp": ["2012-01-01 01:00:00"] * len(cids),
            "completeness_pct": [100.0] * len(cids),
            "active_zero_pct": [0.0] * len(cids),
            "mean_kw": [10.0] * len(cids),
            "max_kw": [100.0] * len(cids),
        }
    )


@pytest.mark.unit
def test_canonical_four_readings_100_120_140_160_produce_130_kw_and_130_kwh() -> None:
    idx = pd.to_datetime(
        [
            "2012-01-01 00:15:00",
            "2012-01-01 00:30:00",
            "2012-01-01 00:45:00",
            "2012-01-01 01:00:00",
        ]
    )
    df = pd.DataFrame(
        {
            "C1": [100.0, 120.0, 140.0, 160.0],
            "audit_imputed_count": [0, 0, 0, 0],
            "audit_dst_adjusted": [False, False, False, False],
            "audit_suspicious_spike_count": [0, 0, 0, 0],
        },
        index=idx,
    )
    settings = load_transformation_settings("configs/transformation.yaml")
    hourly_df, _, stats = transform_to_hourly_community(df, _build_profile(["C1"]), settings)

    assert len(hourly_df) == 1
    row = hourly_df.iloc[0]
    assert row["timestamp_start"] == pd.Timestamp("2012-01-01 00:00:00")
    assert row["avg_power_kw"] == pytest.approx(130.0)
    assert row["energy_kwh"] == pytest.approx(130.0)
    assert row["peak_15min_kw"] == pytest.approx(160.0)
    assert row["min_15min_kw"] == pytest.approx(100.0)
    assert stats["energy_conservation_15m_vs_hourly_diff_kwh"] == pytest.approx(0.0)


@pytest.mark.unit
def test_multi_customer_decimal_precision_and_timestamp_boundaries(tmp_path) -> None:
    # Span boundary across 2012-01-01 00:15..01:00 and 2014-12-31 23:15..2015-01-01 00:00
    idx = pd.to_datetime(
        [
            "2012-01-01 00:15:00",
            "2012-01-01 00:30:00",
            "2012-01-01 00:45:00",
            "2012-01-01 01:00:00",
            "2014-12-31 23:15:00",
            "2014-12-31 23:30:00",
            "2014-12-31 23:45:00",
            "2015-01-01 00:00:00",
        ]
    )
    c1 = np.array([1.26903553299492] * 4 + [2.53807106598985] * 4)
    c2 = np.array([19.3076123456789] * 4 + [9.32090545938748] * 4)
    c3 = np.array([100.123456789123] * 4 + [200.987654321987] * 4)

    cleaned_df = pd.DataFrame(
        {
            "C1": c1,
            "C2": c2,
            "C3": c3,
            "audit_imputed_count": np.zeros(8, dtype=int),
            "audit_dst_adjusted": np.zeros(8, dtype=bool),
            "audit_suspicious_spike_count": np.zeros(8, dtype=int),
        },
        index=idx,
    )
    cleaned_path = tmp_path / "cleaned.parquet"
    cleaned_df.to_parquet(cleaned_path, index=True)
    profile_path = tmp_path / "profile.csv"
    _build_profile(["C1", "C2", "C3"]).to_csv(profile_path, index=False)

    base = load_transformation_settings("configs/transformation.yaml")
    settings = base.model_copy(
        update={
            "input": base.input.model_copy(
                update={
                    "cleaned_parquet": cleaned_path,
                    "customer_profile_csv": profile_path,
                    "cleaning_report_json": tmp_path / "none.json",
                }
            ),
            "outputs": base.outputs.model_copy(
                update={
                    "processed_dir": tmp_path / "processed",
                    "report_dir": tmp_path / "reports",
                    "log_file": tmp_path / "logs" / "tx.jsonl",
                }
            ),
        }
    )
    res = run_transformation_pipeline(settings)
    hdf = res.hourly_df

    assert hdf["timestamp_start"].dt.strftime("%Y-%m-%d %H:%M:%S").tolist() == [
        "2012-01-01 00:00:00",
        "2014-12-31 23:00:00",
    ]
    expected_h0 = float(c1[0] + c2[0] + c3[0])
    expected_h1 = float(c1[4] + c2[4] + c3[4])
    assert hdf.iloc[0]["avg_power_kw"] == pytest.approx(expected_h0, rel=1e-12)
    assert hdf.iloc[0]["energy_kwh"] == pytest.approx(expected_h0, rel=1e-12)
    assert hdf.iloc[1]["avg_power_kw"] == pytest.approx(expected_h1, rel=1e-12)

    # CSV round-trip precision
    csv_df = pd.read_csv(res.output_paths["hourly_csv"])
    assert csv_df.iloc[0]["energy_kwh"] == pytest.approx(expected_h0, rel=1e-10)
    assert csv_df.iloc[1]["energy_kwh"] == pytest.approx(expected_h1, rel=1e-10)


@pytest.mark.unit
def test_duplicate_intervals_missing_intervals_and_incomplete_customer_coverage() -> None:
    settings = load_transformation_settings("configs/transformation.yaml")

    # Duplicate 15-min timestamps must raise DataValidationError
    dup_idx = pd.to_datetime(["2012-01-01 00:15:00", "2012-01-01 00:15:00"])
    dup_df = pd.DataFrame(
        {
            "C1": [10.0, 20.0],
            "audit_imputed_count": [0, 0],
            "audit_dst_adjusted": [False, False],
            "audit_suspicious_spike_count": [0, 0],
        },
        index=dup_idx,
    )
    with pytest.raises(DataValidationError, match="duplicate"):
        transform_to_hourly_community(dup_df, _build_profile(["C1"]), settings)

    # Incomplete customer coverage: missing required customer column raises ProcessingError
    valid_idx = pd.to_datetime(["2012-01-01 00:15:00"])
    miss_col_df = pd.DataFrame(
        {
            "C1": [10.0],
            "audit_imputed_count": [0],
            "audit_dst_adjusted": [False],
            "audit_suspicious_spike_count": [0],
        },
        index=valid_idx,
    )
    with pytest.raises(ProcessingError, match="missing approved customer"):
        transform_to_hourly_community(miss_col_df, _build_profile(["C1", "C2"]), settings)

    # Incomplete customer coverage: NaN cell raises DataValidationError
    nan_df = pd.DataFrame(
        {
            "C1": [np.nan],
            "audit_imputed_count": [0],
            "audit_dst_adjusted": [False],
            "audit_suspicious_spike_count": [0],
        },
        index=valid_idx,
    )
    with pytest.raises(DataValidationError, match="NaN"):
        transform_to_hourly_community(nan_df, _build_profile(["C1"]), settings)

    # Missing 1 interval out of 4 -> observed_intervals=3, completeness_ratio=0.75, not complete
    miss_int_idx = pd.to_datetime(
        ["2012-01-01 00:15:00", "2012-01-01 00:30:00", "2012-01-01 01:00:00"]
    )
    miss_int_df = pd.DataFrame(
        {
            "C1": [100.0, 100.0, 100.0],
            "audit_imputed_count": [0, 0, 0],
            "audit_dst_adjusted": [False, False, False],
            "audit_suspicious_spike_count": [0, 0, 0],
        },
        index=miss_int_idx,
    )
    hdf, _, stats = transform_to_hourly_community(miss_int_df, _build_profile(["C1"]), settings)
    assert stats["incomplete_hours_detected"] == 1
    assert int(hdf.iloc[0]["observed_intervals"]) == 3
    assert hdf.iloc[0]["completeness_ratio"] == pytest.approx(0.75)
    assert bool(hdf.iloc[0]["is_complete_hour"]) is False
    assert hdf.iloc[0]["energy_kwh"] == pytest.approx(75.0)  # 3 * 0.25h * 100 kW


@pytest.mark.unit
def test_database_pk_fk_invalid_inserts_and_transaction_rollback() -> None:
    engine = _sqlite_fk_engine()

    # FK constraint: inserting customer without parent dataset must fail
    with (
        pytest.raises(IntegrityError),
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn,
    ):
        conn.execute(
            text(
                "INSERT INTO customers (dataset_id, customer_id, selected_for_community, "
                "completeness_pct, active_zero_pct, mean_kw, max_kw) "
                "VALUES ('missing_ds', 'C1', 1, 100.0, 0.0, 10.0, 20.0)"
            )
        )

    # Valid load of dataset v1
    idx = pd.to_datetime(["2012-01-01 00:00:00", "2012-01-01 01:00:00"])
    hourly_df = pd.DataFrame(
        {
            "dataset_id": ["ds1", "ds1"],
            "timestamp_start": idx,
            "avg_power_kw": [100.0, 200.0],
            "energy_kwh": [100.0, 200.0],
            "peak_15min_kw": [110.0, 210.0],
            "min_15min_kw": [90.0, 190.0],
            "customer_count": [1, 1],
            "observed_intervals": [4, 4],
            "expected_intervals": [4, 4],
            "completeness_ratio": [1.0, 1.0],
            "is_complete_hour": [True, True],
            "imputed_interval_count": [0, 0],
            "imputed_cell_count": [0, 0],
            "dst_adjusted_intervals": [0, 0],
            "suspicious_spike_count": [0, 0],
            "is_simulated_aggregate": [True, True],
        }
    )
    customers_df = _build_profile(["C1"])
    customers_df["dataset_id"] = "ds1"
    meta = {
        "dataset_id": "ds1",
        "dataset_name": "Test DS",
        "source_name": "Test",
        "source_url": "https://example.com",
        "timezone": "Europe/Lisbon",
        "timestamp_convention": "interval_start_left_closed_left",
        "power_unit": "kW",
        "energy_unit": "kWh",
        "resolution_minutes": 60,
        "customer_count": 1,
        "customer_population_hash": compute_customer_population_hash(["C1"]),
        "start_timestamp": "2012-01-01 00:00:00",
        "end_timestamp": "2012-01-01 01:00:00",
        "row_count": 2,
        "is_simulated_community": True,
        "processed_file_sha256": "a" * 64,
        "created_at_utc": "2026-12-06T00:00:00+00:00",
        "updated_at_utc": "2026-12-06T00:00:00+00:00",
    }
    quality = [
        {
            "dataset_id": "ds1",
            "stage": "transformation",
            "metric_name": "final_hourly_rows",
            "metric_value": 2.0,
            "details": "ok",
            "recorded_at_utc": "2026-12-06T00:00:00+00:00",
        }
    ]

    summary = load_processed_to_database(
        engine,
        dataset_metadata=meta,
        customers_df=customers_df,
        hourly_df=hourly_df,
        quality_records=quality,
    )
    assert summary.db_hourly_rows_verified == 2

    # PK duplicate raw insert must fail
    with (
        pytest.raises(IntegrityError),
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn,
    ):
        conn.execute(
            text(
                "INSERT INTO customers (dataset_id, customer_id, selected_for_community, "
                "completeness_pct, active_zero_pct, mean_kw, max_kw) "
                "VALUES ('ds1', 'C1', 1, 100.0, 0.0, 10.0, 20.0)"
            )
        )

    # Transaction rollback check: change dataset_name AND violate observed_intervals=5 in same tx
    bad_meta = dict(meta)
    bad_meta["dataset_name"] = "SHOULD_ROLL_BACK"
    bad_hourly = hourly_df.copy()
    bad_hourly.loc[1, "observed_intervals"] = 5

    with pytest.raises(DatabaseConnectionError, match="Transactional load failed"):
        load_processed_to_database(
            engine,
            dataset_metadata=bad_meta,
            customers_df=customers_df,
            hourly_df=bad_hourly,
            quality_records=quality,
        )

    # Verify dataset_name remained "Test DS" and energy_kwh remained intact after rollback
    with engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).connect() as conn:
        ds_name = conn.execute(
            select(DatasetRecord.dataset_name).where(DatasetRecord.dataset_id == "ds1")
        ).scalar_one()
        assert ds_name == "Test DS"
        cust_count = conn.execute(select(CustomerRecord.customer_id)).scalars().all()
        assert cust_count == ["C1"]
        rows = conn.execute(select(HourlyEnergyReading.energy_kwh)).scalars().all()
        assert sorted(rows) == [100.0, 200.0]

    verify_file_to_db_consistency(
        engine,
        dataset_id="ds1",
        hourly_df=hourly_df,
        customers_df=customers_df,
        quality_records=quality,
        expected_sha256="a" * 64,
    )
    engine.dispose()
