"""Transactional, idempotent database loader and file-to-DB consistency verifier."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from gridsmart.db_models import (
    SCHEMA_NAME,
    CustomerRecord,
    DataQualityRecord,
    DatasetRecord,
    HourlyEnergyReading,
)
from gridsmart.exceptions import DatabaseConnectionError, DataValidationError
from gridsmart.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class DatabaseLoadSummary:
    """Summary of transactional DB load and file-to-DB consistency verification."""

    dataset_id: str
    customers_upserted: int
    hourly_rows_upserted: int
    quality_records_upserted: int
    db_hourly_rows_verified: int
    db_customers_verified: int
    energy_kwh_diff: float


def _dialect_insert(conn: Connection, table: Any) -> Any:
    if conn.dialect.name == "postgresql":
        return pg_insert(table)
    if conn.dialect.name == "sqlite":
        return sqlite_insert(table)
    raise DatabaseConnectionError(f"Unsupported database dialect: {conn.dialect.name}")


def _parse_iso_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _parse_optional_dt(value: Any) -> datetime | None:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return None
    return pd.Timestamp(str(value)).to_pydatetime()


def load_processed_to_database(
    engine: Engine,
    *,
    dataset_metadata: dict[str, Any],
    customers_df: pd.DataFrame,
    hourly_df: pd.DataFrame,
    quality_records: list[dict[str, Any]],
    batch_size: int = 2000,
) -> DatabaseLoadSummary:
    """Atomically and idempotently upsert dataset metadata, customers, hourly load, and quality."""
    dataset_id = str(dataset_metadata["dataset_id"])

    ds_row = {
        "dataset_id": dataset_id,
        "dataset_name": str(dataset_metadata["dataset_name"]),
        "source_name": str(dataset_metadata["source_name"]),
        "source_url": str(dataset_metadata["source_url"]),
        "timezone": str(dataset_metadata["timezone"]),
        "timestamp_convention": str(dataset_metadata["timestamp_convention"]),
        "power_unit": str(dataset_metadata["power_unit"]),
        "energy_unit": str(dataset_metadata["energy_unit"]),
        "resolution_minutes": int(dataset_metadata["resolution_minutes"]),
        "customer_count": int(dataset_metadata["customer_count"]),
        "customer_population_hash": str(dataset_metadata["customer_population_hash"]),
        "start_timestamp": pd.Timestamp(str(dataset_metadata["start_timestamp"])).to_pydatetime(),
        "end_timestamp": pd.Timestamp(str(dataset_metadata["end_timestamp"])).to_pydatetime(),
        "row_count": int(dataset_metadata["row_count"]),
        "is_simulated_community": bool(dataset_metadata["is_simulated_community"]),
        "processed_file_sha256": str(dataset_metadata["processed_file_sha256"]),
        "created_at_utc": _parse_iso_dt(dataset_metadata["created_at_utc"]),
        "updated_at_utc": _parse_iso_dt(dataset_metadata["updated_at_utc"]),
    }

    customer_rows = [
        {
            "dataset_id": str(row["dataset_id"]),
            "customer_id": str(row["customer_id"]),
            "selected_for_community": bool(row["selected_for_community"]),
            "first_nonzero_timestamp": _parse_optional_dt(row["first_nonzero_timestamp"]),
            "last_nonzero_timestamp": _parse_optional_dt(row["last_nonzero_timestamp"]),
            "completeness_pct": float(row["completeness_pct"]),
            "active_zero_pct": float(row["active_zero_pct"]),
            "mean_kw": float(row["mean_kw"]),
            "max_kw": float(row["max_kw"]),
        }
        for row in customers_df.to_dict("records")
    ]

    hourly_rows = [
        {
            "dataset_id": str(row["dataset_id"]),
            "timestamp_start": pd.Timestamp(row["timestamp_start"]).to_pydatetime(),
            "avg_power_kw": float(row["avg_power_kw"]),
            "energy_kwh": float(row["energy_kwh"]),
            "peak_15min_kw": float(row["peak_15min_kw"]),
            "min_15min_kw": float(row["min_15min_kw"]),
            "customer_count": int(row["customer_count"]),
            "observed_intervals": int(row["observed_intervals"]),
            "expected_intervals": int(row["expected_intervals"]),
            "completeness_ratio": float(row["completeness_ratio"]),
            "is_complete_hour": bool(row["is_complete_hour"]),
            "imputed_interval_count": int(row["imputed_interval_count"]),
            "imputed_cell_count": int(row["imputed_cell_count"]),
            "dst_adjusted_intervals": int(row["dst_adjusted_intervals"]),
            "suspicious_spike_count": int(row["suspicious_spike_count"]),
            "is_simulated_aggregate": bool(row["is_simulated_aggregate"]),
        }
        for row in hourly_df.to_dict("records")
    ]

    quality_rows = [
        {
            "dataset_id": str(rec["dataset_id"]),
            "stage": str(rec["stage"]),
            "metric_name": str(rec["metric_name"]),
            "metric_value": float(rec["metric_value"]),
            "details": str(rec.get("details", "")),
            "recorded_at_utc": _parse_iso_dt(rec["recorded_at_utc"]),
        }
        for rec in quality_records
    ]

    conn_ctx = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin()
        if engine.dialect.name == "sqlite"
        else engine.begin()
    )

    try:
        with conn_ctx as conn:
            # 1. Upsert dataset metadata
            ds_stmt = _dialect_insert(conn, DatasetRecord).values([ds_row])
            ds_update = {
                col: getattr(ds_stmt.excluded, col)
                for col in ds_row
                if col not in ("dataset_id", "created_at_utc")
            }
            conn.execute(
                ds_stmt.on_conflict_do_update(
                    index_elements=["dataset_id"],
                    set_=ds_update,
                )
            )

            # 2. Upsert customers in batches
            for start in range(0, len(customer_rows), batch_size):
                batch = customer_rows[start : start + batch_size]
                c_stmt = _dialect_insert(conn, CustomerRecord).values(batch)
                c_update = {
                    col: getattr(c_stmt.excluded, col)
                    for col in batch[0]
                    if col not in ("dataset_id", "customer_id")
                }
                conn.execute(
                    c_stmt.on_conflict_do_update(
                        index_elements=["dataset_id", "customer_id"],
                        set_=c_update,
                    )
                )

            # 3. Upsert hourly readings in batches
            for start in range(0, len(hourly_rows), batch_size):
                batch = hourly_rows[start : start + batch_size]
                h_stmt = _dialect_insert(conn, HourlyEnergyReading).values(batch)
                h_update = {
                    col: getattr(h_stmt.excluded, col)
                    for col in batch[0]
                    if col not in ("dataset_id", "timestamp_start")
                }
                conn.execute(
                    h_stmt.on_conflict_do_update(
                        index_elements=["dataset_id", "timestamp_start"],
                        set_=h_update,
                    )
                )

            # 4. Upsert quality records
            if quality_rows:
                q_stmt = _dialect_insert(conn, DataQualityRecord).values(quality_rows)
                q_update = {
                    col: getattr(q_stmt.excluded, col)
                    for col in ("metric_value", "details", "recorded_at_utc")
                }
                conn.execute(
                    q_stmt.on_conflict_do_update(
                        index_elements=["dataset_id", "stage", "metric_name"],
                        set_=q_update,
                    )
                )
    except SQLAlchemyError as exc:
        raise DatabaseConnectionError(
            f"Transactional load failed for dataset {dataset_id}: {exc}"
        ) from exc

    summary = verify_file_to_db_consistency(
        engine,
        dataset_id=dataset_id,
        hourly_df=hourly_df,
        customers_df=customers_df,
        quality_records=quality_records,
        expected_sha256=str(dataset_metadata["processed_file_sha256"]),
    )
    logger.info(
        "Database load and consistency verification succeeded",
        extra={
            "dataset_id": dataset_id,
            "hourly_rows_verified": summary.db_hourly_rows_verified,
            "customers_verified": summary.db_customers_verified,
            "energy_kwh_diff": summary.energy_kwh_diff,
        },
    )
    return summary


def verify_file_to_db_consistency(
    engine: Engine,
    *,
    dataset_id: str,
    hourly_df: pd.DataFrame,
    customers_df: pd.DataFrame,
    quality_records: list[dict[str, Any]],
    expected_sha256: str,
    tolerance: float = 1e-4,
) -> DatabaseLoadSummary:
    """Query PostgreSQL and verify exact consistency with exported files."""
    conn_ctx = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).connect()
        if engine.dialect.name == "sqlite"
        else engine.connect()
    )

    try:
        with conn_ctx as conn:
            db_sha = conn.execute(
                select(DatasetRecord.processed_file_sha256).where(
                    DatasetRecord.dataset_id == dataset_id
                )
            ).scalar_one_or_none()
            if db_sha is None:
                raise DataValidationError(f"Dataset metadata not found in DB: {dataset_id}")
            if db_sha != expected_sha256:
                raise DataValidationError("Dataset SHA-256 mismatch between file and DB")

            db_cust_ids = sorted(
                conn.execute(
                    select(CustomerRecord.customer_id).where(
                        CustomerRecord.dataset_id == dataset_id
                    )
                )
                .scalars()
                .all()
            )
            file_cust_ids = sorted(customers_df["customer_id"].astype(str).tolist())
            if db_cust_ids != file_cust_ids:
                raise DataValidationError(
                    f"Customer population mismatch: db={len(db_cust_ids)}, "
                    f"file={len(file_cust_ids)}"
                )

            agg_row = conn.execute(
                select(
                    func.count(HourlyEnergyReading.timestamp_start),
                    func.sum(HourlyEnergyReading.energy_kwh),
                    func.sum(HourlyEnergyReading.avg_power_kw),
                    func.max(HourlyEnergyReading.peak_15min_kw),
                    func.sum(HourlyEnergyReading.imputed_cell_count),
                    func.sum(HourlyEnergyReading.suspicious_spike_count),
                    func.min(HourlyEnergyReading.timestamp_start),
                    func.max(HourlyEnergyReading.timestamp_start),
                ).where(HourlyEnergyReading.dataset_id == dataset_id)
            ).one()

            db_count = int(agg_row[0] or 0)
            if db_count != len(hourly_df):
                raise DataValidationError(
                    f"Hourly row count mismatch: db={db_count}, file={len(hourly_df)}"
                )

            db_energy = float(agg_row[1] or 0.0)
            file_energy = float(hourly_df["energy_kwh"].sum())
            energy_diff = abs(db_energy - file_energy)
            if energy_diff > tolerance:
                raise DataValidationError(
                    f"Energy sum mismatch: db={db_energy}, file={file_energy}"
                )

            db_power_sum = float(agg_row[2] or 0.0)
            file_power_sum = float(hourly_df["avg_power_kw"].sum())
            if abs(db_power_sum - file_power_sum) > tolerance:
                raise DataValidationError(
                    f"Average power sum mismatch: db={db_power_sum}, file={file_power_sum}"
                )

            db_peak = float(agg_row[3] or 0.0)
            file_peak = float(hourly_df["peak_15min_kw"].max())
            if abs(db_peak - file_peak) > tolerance:
                raise DataValidationError(f"Peak kW mismatch: db={db_peak}, file={file_peak}")

            if int(agg_row[4] or 0) != int(hourly_df["imputed_cell_count"].sum()):
                raise DataValidationError("Imputed cell count mismatch between file and DB")

            if int(agg_row[5] or 0) != int(hourly_df["suspicious_spike_count"].sum()):
                raise DataValidationError("Suspicious spike count mismatch between file and DB")

            db_min_ts = pd.Timestamp(agg_row[6])
            db_max_ts = pd.Timestamp(agg_row[7])
            if db_min_ts != pd.Timestamp(hourly_df["timestamp_start"].min()):
                raise DataValidationError("Minimum timestamp mismatch between file and DB")
            if db_max_ts != pd.Timestamp(hourly_df["timestamp_start"].max()):
                raise DataValidationError("Maximum timestamp mismatch between file and DB")

            db_quality_count = int(
                conn.execute(
                    select(func.count(DataQualityRecord.id)).where(
                        DataQualityRecord.dataset_id == dataset_id
                    )
                ).scalar_one()
            )
            if db_quality_count != len(quality_records):
                raise DataValidationError(
                    f"Quality record count mismatch: db={db_quality_count}, "
                    f"file={len(quality_records)}"
                )

            return DatabaseLoadSummary(
                dataset_id=dataset_id,
                customers_upserted=len(file_cust_ids),
                hourly_rows_upserted=len(hourly_df),
                quality_records_upserted=len(quality_records),
                db_hourly_rows_verified=db_count,
                db_customers_verified=len(db_cust_ids),
                energy_kwh_diff=energy_diff,
            )
    except SQLAlchemyError as exc:
        raise DatabaseConnectionError(f"Database verification query failed: {exc}") from exc


def load_from_report_files(engine: Engine, report_json_path: Path) -> DatabaseLoadSummary:
    """Load processed Parquet datasets and metadata from transformation_report.json."""
    if not report_json_path.exists():
        raise FileNotFoundError(f"Transformation report JSON not found: {report_json_path}")

    report = json.loads(report_json_path.read_text(encoding="utf-8"))
    hourly_path = Path(report["exports"]["hourly_parquet"]["path"])
    customers_path = Path(report["exports"]["customers_parquet"]["path"])
    if not hourly_path.exists():
        raise FileNotFoundError(f"Hourly Parquet file not found: {hourly_path}")
    if not customers_path.exists():
        raise FileNotFoundError(f"Customers Parquet file not found: {customers_path}")

    hourly_df = pd.read_parquet(hourly_path)
    customers_df = pd.read_parquet(customers_path)
    return load_processed_to_database(
        engine,
        dataset_metadata=report["dataset_metadata"],
        customers_df=customers_df,
        hourly_df=hourly_df,
        quality_records=report["quality_records"],
    )
