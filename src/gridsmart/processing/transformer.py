"""Hourly community aggregation, unit conversion, and Parquet/CSV export pipeline."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from gridsmart.exceptions import DataValidationError, ProcessingError
from gridsmart.ingestion.manifest import compute_sha256
from gridsmart.logging import get_logger
from gridsmart.processing.cleaner import AUDIT_COLUMNS
from gridsmart.processing.transform_config import TransformationSettings

logger = get_logger(__name__)


@dataclass(frozen=True)
class TransformationResult:
    """In-memory and persisted outputs of Module 05 hourly transformation."""

    hourly_df: pd.DataFrame
    customers_df: pd.DataFrame
    quality_records: list[dict[str, object]]
    dataset_metadata: dict[str, object]
    output_paths: dict[str, Path]


def compute_customer_population_hash(customer_ids: list[str]) -> str:
    """Return a deterministic SHA-256 hash of the sorted approved customer IDs."""
    joined = "\n".join(sorted(customer_ids)).encode("utf-8")
    return hashlib.sha256(joined).hexdigest()


def transform_to_hourly_community(
    cleaned_df: pd.DataFrame,
    customers_profile_df: pd.DataFrame,
    settings: TransformationSettings,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, object]]:
    """Aggregate simultaneous 15-minute customer loads into hourly community kW and kWh.

    Timestamp convention:
    Raw UCI timestamps represent interval end times. Shifting by
    ``source_timestamp_offset_minutes`` (default ``-15``) converts each interval
    to its start time before flooring to ``target_resolution_minutes`` (60 min),
    so ``00:15..01:00`` maps to hour ``00:00``.
    """
    if cleaned_df.empty:
        raise ProcessingError("Cleaned dataset is empty; cannot transform to hourly")

    if not isinstance(cleaned_df.index, pd.DatetimeIndex):
        raise ProcessingError("Cleaned dataset must use a DatetimeIndex")

    if cleaned_df.index.duplicated().any():
        dup_cnt = int(cleaned_df.index.duplicated().sum())
        raise DataValidationError(
            f"Cleaned dataset contains {dup_cnt} duplicate 15-minute timestamp(s)"
        )

    selected_customers = (
        customers_profile_df.loc[
            customers_profile_df["selected_for_community"].astype(bool), "customer_id"
        ]
        .astype(str)
        .tolist()
    )
    if not selected_customers:
        raise ProcessingError("No selected customers found in customer profile")

    missing_cols = [c for c in selected_customers if c not in cleaned_df.columns]
    if missing_cols:
        raise ProcessingError(
            f"Cleaned dataset missing approved customer columns: {missing_cols[:5]}"
        )

    # Ensure strictly consistent customer population across the entire analysis period
    load_matrix = cleaned_df[selected_customers]
    if load_matrix.isna().any().any():
        raise DataValidationError("Cleaned load matrix contains NaN values prior to aggregation")
    arr = load_matrix.to_numpy(dtype=np.float64, copy=False)
    if np.isinf(arr).any() or (arr < 0.0).any():
        raise DataValidationError("Cleaned load matrix contains infinite or negative values")

    interval_hours = settings.input.source_interval_minutes / 60.0
    community_15m_kw = arr.sum(axis=1)
    community_15m_kwh = community_15m_kw * interval_hours

    for audit_col in AUDIT_COLUMNS:
        if audit_col not in cleaned_df.columns:
            raise ProcessingError(f"Missing expected audit column: {audit_col}")

    interval_df = pd.DataFrame(
        {
            "community_power_kw": community_15m_kw,
            "interval_energy_kwh": community_15m_kwh,
            "imputed_cell_count": cleaned_df["audit_imputed_count"].to_numpy(dtype=np.int64),
            "imputed_interval_flag": (
                cleaned_df["audit_imputed_count"].to_numpy(dtype=np.int64) > 0
            ).astype(np.int64),
            "dst_adjusted_flag": cleaned_df["audit_dst_adjusted"]
            .astype(int)
            .to_numpy(dtype=np.int64),
            "suspicious_spike_count": cleaned_df["audit_suspicious_spike_count"].to_numpy(
                dtype=np.int64
            ),
        },
        index=cleaned_df.index,
    )

    shifted_index = interval_df.index + pd.Timedelta(
        minutes=settings.transformation.source_timestamp_offset_minutes
    )
    hour_buckets = shifted_index.floor(
        pd.Timedelta(minutes=settings.input.target_resolution_minutes)
    )
    interval_df["timestamp_start"] = hour_buckets

    grouped = interval_df.groupby("timestamp_start", sort=True)
    hourly_df = grouped.agg(
        avg_power_kw=("community_power_kw", "mean"),
        energy_kwh=("interval_energy_kwh", "sum"),
        peak_15min_kw=("community_power_kw", "max"),
        min_15min_kw=("community_power_kw", "min"),
        observed_intervals=("community_power_kw", "count"),
        imputed_interval_count=("imputed_interval_flag", "sum"),
        imputed_cell_count=("imputed_cell_count", "sum"),
        dst_adjusted_intervals=("dst_adjusted_flag", "sum"),
        suspicious_spike_count=("suspicious_spike_count", "sum"),
    ).reset_index()

    expected_n = settings.transformation.expected_intervals_per_hour
    min_complete_n = settings.transformation.min_intervals_for_complete_hour
    n_customers = len(selected_customers)

    hourly_df["dataset_id"] = settings.dataset.dataset_id
    hourly_df["customer_count"] = n_customers
    hourly_df["expected_intervals"] = expected_n
    hourly_df["completeness_ratio"] = hourly_df["observed_intervals"] / float(expected_n)
    hourly_df["is_complete_hour"] = hourly_df["observed_intervals"] >= min_complete_n
    hourly_df["is_simulated_aggregate"] = True

    total_hours_before_policy = int(len(hourly_df))
    incomplete_hours_count = int((~hourly_df["is_complete_hour"]).sum())
    if incomplete_hours_count > 0:
        logger.warning(
            "Incomplete hourly intervals detected",
            extra={
                "incomplete_hours": incomplete_hours_count,
                "policy": settings.transformation.incomplete_hour_policy,
            },
        )
        if settings.transformation.incomplete_hour_policy == "drop_incomplete":
            hourly_df = hourly_df.loc[hourly_df["is_complete_hour"]].reset_index(drop=True)

    # Deterministic column order
    hourly_df = hourly_df[
        [
            "dataset_id",
            "timestamp_start",
            "avg_power_kw",
            "energy_kwh",
            "peak_15min_kw",
            "min_15min_kw",
            "customer_count",
            "observed_intervals",
            "expected_intervals",
            "completeness_ratio",
            "is_complete_hour",
            "imputed_interval_count",
            "imputed_cell_count",
            "dst_adjusted_intervals",
            "suspicious_spike_count",
            "is_simulated_aggregate",
        ]
    ]

    # Build consistent community customers metadata table
    cust_sub = customers_profile_df.loc[
        customers_profile_df["customer_id"].isin(selected_customers)
    ].copy()
    cust_sub["dataset_id"] = settings.dataset.dataset_id
    customers_out = (
        cust_sub[
            [
                "dataset_id",
                "customer_id",
                "selected_for_community",
                "first_nonzero_timestamp",
                "last_nonzero_timestamp",
                "completeness_pct",
                "active_zero_pct",
                "mean_kw",
                "max_kw",
            ]
        ]
        .sort_values("customer_id")
        .reset_index(drop=True)
    )

    stats = {
        "total_15min_intervals": int(len(cleaned_df)),
        "total_hours_before_policy": total_hours_before_policy,
        "incomplete_hours_detected": incomplete_hours_count,
        "final_hourly_rows": int(len(hourly_df)),
        "customer_count": n_customers,
        "customer_population_hash": compute_customer_population_hash(selected_customers),
        "total_energy_kwh": float(hourly_df["energy_kwh"].sum()),
        "hourly_avg_power_mean_kw": float(hourly_df["avg_power_kw"].mean()),
        "hourly_avg_power_max_kw": float(hourly_df["avg_power_kw"].max()),
        "peak_15min_max_kw": float(hourly_df["peak_15min_kw"].max()),
        "energy_conservation_15m_vs_hourly_diff_kwh": float(
            abs(
                interval_df.loc[
                    interval_df["timestamp_start"].isin(hourly_df["timestamp_start"]),
                    "interval_energy_kwh",
                ].sum()
                - hourly_df["energy_kwh"].sum()
            )
        ),
    }
    return hourly_df, customers_out, stats


def run_transformation_pipeline(settings: TransformationSettings) -> TransformationResult:
    """Load cleaned 15-min Parquet, aggregate to hourly kW/kWh, export Parquet/CSV & report."""
    cleaned_path = settings.input.cleaned_parquet
    profile_path = settings.input.customer_profile_csv
    if not cleaned_path.exists():
        raise FileNotFoundError(f"Cleaned Parquet not found: {cleaned_path}")
    if not profile_path.exists():
        raise FileNotFoundError(f"Customer profile CSV not found: {profile_path}")

    cleaned_df = pd.read_parquet(cleaned_path)
    customers_profile_df = pd.read_csv(profile_path)

    hourly_df, customers_df, stats = transform_to_hourly_community(
        cleaned_df, customers_profile_df, settings
    )

    processed_dir = settings.outputs.processed_dir
    report_dir = settings.outputs.report_dir
    processed_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    hourly_parquet = settings.outputs.hourly_parquet_path
    hourly_csv = settings.outputs.hourly_csv_path
    cust_parquet = settings.outputs.customers_parquet_path
    cust_csv = settings.outputs.customers_csv_path

    hourly_df.to_parquet(hourly_parquet, index=False)
    hourly_csv_df = hourly_df.copy()
    hourly_csv_df["timestamp_start"] = hourly_csv_df["timestamp_start"].dt.strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    hourly_csv_df.to_csv(hourly_csv, index=False)

    customers_df.to_parquet(cust_parquet, index=False)
    customers_df.to_csv(cust_csv, index=False)

    parquet_sha = compute_sha256(hourly_parquet)
    csv_sha = compute_sha256(hourly_csv)

    now_iso = datetime.now(tz=UTC).isoformat()
    dataset_metadata: dict[str, object] = {
        "dataset_id": settings.dataset.dataset_id,
        "dataset_name": settings.dataset.dataset_name,
        "source_name": settings.dataset.source_name,
        "source_url": settings.dataset.source_url,
        "timezone": settings.dataset.timezone,
        "timestamp_convention": settings.dataset.timestamp_convention,
        "power_unit": settings.dataset.power_unit,
        "energy_unit": settings.dataset.energy_unit,
        "resolution_minutes": settings.input.target_resolution_minutes,
        "customer_count": stats["customer_count"],
        "customer_population_hash": stats["customer_population_hash"],
        "start_timestamp": hourly_df["timestamp_start"].min().strftime("%Y-%m-%d %H:%M:%S"),
        "end_timestamp": hourly_df["timestamp_start"].max().strftime("%Y-%m-%d %H:%M:%S"),
        "row_count": stats["final_hourly_rows"],
        "is_simulated_community": True,
        "processed_file_sha256": parquet_sha,
        "created_at_utc": now_iso,
        "updated_at_utc": now_iso,
    }

    quality_records: list[dict[str, object]] = [
        {
            "dataset_id": settings.dataset.dataset_id,
            "stage": "transformation",
            "metric_name": "total_15min_intervals",
            "metric_value": float(stats["total_15min_intervals"]),
            "details": "Validated 15-minute intervals aggregated",
            "recorded_at_utc": now_iso,
        },
        {
            "dataset_id": settings.dataset.dataset_id,
            "stage": "transformation",
            "metric_name": "final_hourly_rows",
            "metric_value": float(stats["final_hourly_rows"]),
            "details": "Hourly community aggregate records exported",
            "recorded_at_utc": now_iso,
        },
        {
            "dataset_id": settings.dataset.dataset_id,
            "stage": "transformation",
            "metric_name": "incomplete_hours_detected",
            "metric_value": float(stats["incomplete_hours_detected"]),
            "details": f"Policy={settings.transformation.incomplete_hour_policy}",
            "recorded_at_utc": now_iso,
        },
        {
            "dataset_id": settings.dataset.dataset_id,
            "stage": "transformation",
            "metric_name": "total_energy_kwh",
            "metric_value": float(stats["total_energy_kwh"]),
            "details": "Sum of interval_energy_kwh across exported hours",
            "recorded_at_utc": now_iso,
        },
        {
            "dataset_id": settings.dataset.dataset_id,
            "stage": "transformation",
            "metric_name": "energy_conservation_diff_kwh",
            "metric_value": float(stats["energy_conservation_15m_vs_hourly_diff_kwh"]),
            "details": "Absolute kWh difference between 15-min intervals and hourly sums",
            "recorded_at_utc": now_iso,
        },
    ]

    if settings.input.cleaning_report_json.exists():
        clean_rep = json.loads(settings.input.cleaning_report_json.read_text(encoding="utf-8"))
        rec = clean_rep.get("reconciliation", {})
        for key in (
            "corrected_cells_count",
            "imputed_cells_count",
            "dst_adjusted_cells_count",
            "flagged_spike_cells_count",
            "quarantined_unimputable_rows",
        ):
            if key in rec:
                quality_records.append(
                    {
                        "dataset_id": settings.dataset.dataset_id,
                        "stage": "cleaning",
                        "metric_name": key,
                        "metric_value": float(rec[key]),
                        "details": "Carried forward from Module 04 cleaning report",
                        "recorded_at_utc": now_iso,
                    }
                )

    report_payload = {
        "schema_version": "1.0",
        "generated_at_utc": now_iso,
        "dataset_metadata": dataset_metadata,
        "statistics": stats,
        "exports": {
            "hourly_parquet": {"path": hourly_parquet.as_posix(), "sha256": parquet_sha},
            "hourly_csv": {"path": hourly_csv.as_posix(), "sha256": csv_sha},
            "customers_parquet": {"path": cust_parquet.as_posix()},
            "customers_csv": {"path": cust_csv.as_posix()},
        },
        "quality_records": quality_records,
    }
    report_json = settings.outputs.report_json_path
    tmp_json = report_json.with_suffix(".json.tmp")
    tmp_json.write_text(json.dumps(report_payload, indent=2) + "\n", encoding="utf-8")
    tmp_json.replace(report_json)

    md_lines = [
        "# Data Transformation Report — Module 05",
        "",
        f"- **Generated (UTC):** {now_iso}",
        f"- **Dataset ID:** `{settings.dataset.dataset_id}`",
        (
            "- **Scope Note:** Selected customer aggregate represents a "
            "**simulated community**, not a single physical building."
        ),
        (
            f"- **Timestamp Convention:** `{settings.dataset.timestamp_convention}` "
            "(15-min end-of-interval shifted by "
            f"`{settings.transformation.source_timestamp_offset_minutes} min`, "
            "floored to hour start)."
        ),
        (
            f"- **Units:** Average Power (`{settings.dataset.power_unit}`), "
            f"Energy (`{settings.dataset.energy_unit}`)."
        ),
        "",
        "## 1. Transformation Summary",
        "",
        f"- **15-minute intervals ingested:** `{stats['total_15min_intervals']:,}`",
        (
            f"- **Hourly records exported:** `{stats['final_hourly_rows']:,}` "
            f"(`{dataset_metadata['start_timestamp']}` to "
            f"`{dataset_metadata['end_timestamp']}`)"
        ),
        (
            f"- **Incomplete hours detected:** `{stats['incomplete_hours_detected']:,}` "
            f"(policy: `{settings.transformation.incomplete_hour_policy}`)"
        ),
        (
            f"- **Consistent customer count:** `{stats['customer_count']}` "
            f"(hash: `{stats['customer_population_hash'][:16]}...`)"
        ),
        f"- **Total community energy:** `{stats['total_energy_kwh']:,.2f} kWh`",
        (
            "- **15-min vs hourly kWh conservation diff:** "
            f"`{stats['energy_conservation_15m_vs_hourly_diff_kwh']:.9f} kWh`"
        ),
        f"- **Mean hourly average power:** `{stats['hourly_avg_power_mean_kw']:,.2f} kW`",
        f"- **Max hourly average power:** `{stats['hourly_avg_power_max_kw']:,.2f} kW`",
        f"- **Max 15-min community peak:** `{stats['peak_15min_max_kw']:,.2f} kW`",
        "",
        "## 2. Exported Artifacts",
        "",
        f"- `{hourly_parquet.as_posix()}` (SHA-256 `{parquet_sha}`)",
        f"- `{hourly_csv.as_posix()}` (SHA-256 `{csv_sha}`)",
        f"- `{cust_parquet.as_posix()}` & `{cust_csv.as_posix()}`",
    ]
    report_md = settings.outputs.report_md_path
    report_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    logger.info(
        "Module 05 hourly transformation completed",
        extra={
            "hourly_rows": stats["final_hourly_rows"],
            "customers": stats["customer_count"],
            "incomplete_hours": stats["incomplete_hours_detected"],
            "energy_diff_kwh": stats["energy_conservation_15m_vs_hourly_diff_kwh"],
        },
    )

    return TransformationResult(
        hourly_df=hourly_df,
        customers_df=customers_df,
        quality_records=quality_records,
        dataset_metadata=dataset_metadata,
        output_paths={
            "hourly_parquet": hourly_parquet,
            "hourly_csv": hourly_csv,
            "customers_parquet": cust_parquet,
            "customers_csv": cust_csv,
            "report_json": report_json,
            "report_md": report_md,
        },
    )
