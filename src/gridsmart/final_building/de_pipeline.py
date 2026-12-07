"""Data Engineering pipeline ingesting single combined GridSmart_Final_Raw_Dataset.xlsx."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from gridsmart.final_building.config import FinalBuildingSettings

_APPLIANCE_CANONICAL = {
    "washing_machine": "Washing Machine",
    "washing machine": "Washing Machine",
    "water heater": "Water Heater",
    "ev charger": "EV Charger",
    "dish-washer": "Dishwasher",
    "dishwasher": "Dishwasher",
}


@dataclass
class FinalDEResult:
    raw_flat_rows: int
    raw_appliance_rows: int
    raw_meter_timestamps: int
    cleaned_meter_timestamps: int
    hourly_flat_rows: int
    hourly_building_rows: int
    reconciliation_max_diff_kw: float
    quality_report_path: Path


def run_final_de_pipeline(cfg: FinalBuildingSettings) -> FinalDEResult:
    """Ingest single combined Excel workbook, clean causally, aggregate hourly, & log QA."""
    cfg.paths.ensure_dirs()
    wb_path = cfg.paths.raw_xlsx
    if not wb_path.exists():
        raise FileNotFoundError(f"Combined raw Excel workbook missing: {wb_path}")

    # 1. Read worksheets from the single combined workbook (never modifies raw workbook)
    flats_raw = pd.read_excel(wb_path, sheet_name="Flat_Master", engine="calamine")
    apps_raw = pd.read_excel(wb_path, sheet_name="Appliance_Master", engine="calamine")
    meter_raw = pd.read_excel(wb_path, sheet_name="Raw_Meter_Readings_kW", engine="calamine")
    meta_raw = pd.read_excel(wb_path, sheet_name="Meter_Electrical_Metadata", engine="calamine")
    ops_raw = pd.read_excel(wb_path, sheet_name="Appliance_Consumption", engine="calamine")
    reqs_raw = pd.read_excel(wb_path, sheet_name="Flexible_Device_Requests", engine="calamine")

    rejected_log: list[dict[str, Any]] = []

    # 2. Clean Flat_Master (trim whitespace, log missing optional emails)
    flats_clean = flats_raw.copy()
    raw_fnum = flats_clean["Flat_Number"].astype(str)
    flats_clean["Flat_Number"] = raw_fnum.str.strip()
    ws_fixed = int((raw_fnum != flats_clean["Flat_Number"]).sum())
    missing_email_count = int(flats_clean["Resident_Email_ID"].isna().sum())
    if len(flats_clean) != 200 or flats_clean["Flat_ID"].nunique() != 200:
        raise ValueError("Flat_Master must contain exactly 200 unique flats")

    # 3. Clean Appliance_Master (standardize spellings, enforce FK to Flat_Master)
    apps_clean = apps_raw.copy()
    raw_nm = apps_clean["Appliance_Name"].astype(str)
    mapped_nm = raw_nm.str.strip().str.lower().map(lambda s: _APPLIANCE_CANONICAL.get(s, s))
    apps_clean["Appliance_Name"] = np.where(
        raw_nm.str.strip().str.lower().isin(_APPLIANCE_CANONICAL),
        mapped_nm,
        raw_nm.str.strip(),
    )
    app_names_fixed = int((raw_nm != apps_clean["Appliance_Name"]).sum())
    valid_fids = set(flats_clean["Flat_ID"].astype(str))
    if not set(apps_clean["Flat_ID"].astype(str)).issubset(valid_fids):
        raise ValueError("Orphan Flat_ID found in Appliance_Master")

    # 4. Clean wide-format Raw_Meter_Readings_kW (causal cleaning, no future leakage)
    raw_ts_count = len(meter_raw)
    meter_work = meter_raw.copy()
    meter_work["Timestamp_Clean"] = pd.to_datetime(
        meter_work["Timestamp"].astype(str).str.strip(), format="mixed", errors="coerce"
    )
    bad_ts = meter_work["Timestamp_Clean"].isna()
    if bad_ts.any():
        rejected_log.append(
            {"stage": "timestamp_parse", "reason": "invalid_timestamp", "count": int(bad_ts.sum())}
        )
        meter_work = meter_work[~bad_ts].copy()

    # Sort chronologically and resolve duplicate timestamps (keep first valid ordering)
    meter_work = meter_work.sort_values("Timestamp_Clean").reset_index(drop=True)
    dup_mask = meter_work.duplicated(subset=["Timestamp_Clean"], keep="first")
    dup_count = int(dup_mask.sum())
    if dup_count > 0:
        rejected_log.append(
            {"stage": "deduplication", "reason": "duplicate_timestamp", "count": dup_count}
        )
        meter_work = meter_work[~dup_mask].copy()

    flat_cols = [
        c for c in meter_work.columns if str(c).startswith("Flat_") and str(c).endswith("_kW")
    ]
    sanctioned_map = {
        f"Flat_{row['Flat_Number']}_kW": float(row["Maximum_Allowed_Load_kW"])
        for row in flats_clean.to_dict(orient="records")
    }

    invalid_str_cells = 0
    negative_cells = 0
    missing_cells_raw = 0
    spike_cells_capped = 0

    for col in flat_cols:
        raw_s = meter_work[col]
        raw_norm = raw_s.astype(str).str.strip().str.replace(",", ".", regex=False)
        num_s = pd.to_numeric(raw_norm.where(raw_s.notna(), np.nan), errors="coerce")
        invalid_str_cells += int((raw_s.notna() & num_s.isna()).sum())
        neg = num_s < 0
        negative_cells += int(neg.sum())
        num_s = num_s.mask(neg, np.nan)
        missing_cells_raw += int(num_s.isna().sum())

        cap = sanctioned_map.get(col, 15.0) * 2.0
        spikes = num_s > cap
        spike_cells_capped += int(spikes.sum())
        num_s = num_s.mask(spikes, sanctioned_map.get(col, 15.0))
        meter_work[col] = num_s.astype(np.float64)

    # Reindex to strict 15-min grid to recover dropped intervals causally (ffill only, bfill slot 0)
    full_grid = pd.date_range(
        start=f"{cfg.building.start_date} 00:00:00",
        end=f"{cfg.building.end_date} 23:45:00",
        freq="15min",
    )
    meter_indexed = meter_work.set_index("Timestamp_Clean")[flat_cols].reindex(full_grid)
    missing_timestamps_recovered = int(len(full_grid) - len(meter_work))
    meter_cleaned_wide = meter_indexed.ffill().bfill().fillna(0.3)

    # Hourly aggregation per flat & entire building
    meter_cleaned_wide.index.name = "timestamp_start"
    hourly_wide = meter_cleaned_wide.groupby(meter_cleaned_wide.index.floor("1h")).mean()
    # Energy kWh per hour = hourly mean kW * 1.0 h (= sum of 4 x 15-min kW * 0.25)
    col_to_fid = {
        f"Flat_{row['Flat_Number']}_kW": row["Flat_ID"]
        for row in flats_clean.to_dict(orient="records")
    }
    col_to_fnum = {
        f"Flat_{row['Flat_Number']}_kW": row["Flat_Number"]
        for row in flats_clean.to_dict(orient="records")
    }

    # Vectorized melt to long hourly flat parquet
    hourly_reset = hourly_wide.reset_index().rename(columns={"index": "timestamp_start"})
    hourly_flat_df = hourly_reset.melt(
        id_vars=["timestamp_start"],
        value_vars=flat_cols,
        var_name="flat_col",
        value_name="avg_power_kw",
    )
    hourly_flat_df["Flat_ID"] = hourly_flat_df["flat_col"].map(col_to_fid)
    hourly_flat_df["Flat_Number"] = hourly_flat_df["flat_col"].map(col_to_fnum)
    hourly_flat_df["energy_kwh"] = np.round(hourly_flat_df["avg_power_kw"], 4)
    hourly_flat_df["avg_power_kw"] = np.round(hourly_flat_df["avg_power_kw"], 4)
    hourly_flat_df = hourly_flat_df[
        ["timestamp_start", "Flat_ID", "Flat_Number", "avg_power_kw", "energy_kwh"]
    ]

    hourly_building_df = (
        hourly_flat_df.groupby("timestamp_start", as_index=False)
        .agg(
            total_power_kw=("avg_power_kw", "sum"),
            total_energy_kwh=("energy_kwh", "sum"),
            flat_count=("Flat_ID", "nunique"),
        )
        .sort_values("timestamp_start")
    )

    reconcile_diff = (
        hourly_building_df.set_index("timestamp_start")["total_power_kw"]
        - hourly_flat_df.groupby("timestamp_start")["avg_power_kw"].sum()
    ).abs()
    max_diff_kw = float(reconcile_diff.max())

    # Persist cleaned & processed tables
    c_dir = cfg.paths.cleaned_dir
    p_dir = cfg.paths.processed_dir
    flats_clean.to_parquet(p_dir / "flats_master.parquet", index=False)
    apps_clean.to_parquet(p_dir / "appliances_master.parquet", index=False)
    ops_raw.to_parquet(p_dir / "appliance_consumption.parquet", index=False)
    reqs_raw.to_parquet(p_dir / "flexible_requests.parquet", index=False)
    meta_raw.to_parquet(p_dir / "meter_telemetry_meta.parquet", index=False)
    hourly_flat_df.to_parquet(p_dir / "hourly_flat_consumption.parquet", index=False)
    hourly_building_df.to_parquet(p_dir / "hourly_building_consumption.parquet", index=False)
    (c_dir / "rejected_records.json").write_text(
        json.dumps(rejected_log, indent=2), encoding="utf-8"
    )

    # 5. Data Quality & Processing Report
    dq_report = {
        "building_name": cfg.building.building_name,
        "raw_workbook": str(wb_path),
        "is_synthetic": True,
        "master_cleaning": {
            "flats_count": len(flats_clean),
            "appliances_count": len(apps_clean),
            "flat_whitespace_trimmed": ws_fixed,
            "missing_optional_emails": missing_email_count,
            "appliance_names_standardized": app_names_fixed,
            "foreign_key_valid": True,
        },
        "meter_cleaning": {
            "raw_timestamps": raw_ts_count,
            "cleaned_timestamps": len(meter_cleaned_wide),
            "duplicate_timestamps_resolved": dup_count,
            "missing_timestamps_recovered": missing_timestamps_recovered,
            "invalid_string_cells_remediated": invalid_str_cells,
            "negative_cells_remediated": negative_cells,
            "missing_cells_imputed": missing_cells_raw,
            "spike_cells_capped": spike_cells_capped,
        },
        "aggregations": {
            "hourly_flat_rows": len(hourly_flat_df),
            "hourly_building_rows": len(hourly_building_df),
            "date_start": str(hourly_building_df["timestamp_start"].min()),
            "date_end": str(hourly_building_df["timestamp_start"].max()),
            "building_mean_kw": round(float(hourly_building_df["total_power_kw"].mean()), 2),
            "building_peak_kw": round(float(hourly_building_df["total_power_kw"].max()), 2),
            "flat_to_building_max_diff_kw": round(max_diff_kw, 6),
        },
    }
    dq_path = cfg.paths.reports_dir / "data_quality_report.json"
    dq_path.write_text(json.dumps(dq_report, indent=2), encoding="utf-8")

    # Export human-readable Cleaned Excel Workbook alongside processed parquets
    clean_xlsx_path = p_dir / "GridSmart_Final_Cleaned_Dataset.xlsx"
    recent_cut = pd.to_datetime(hourly_flat_df["timestamp_start"]).max() - pd.Timedelta(days=30)
    hourly_flat_recent = hourly_flat_df[
        pd.to_datetime(hourly_flat_df["timestamp_start"]) >= recent_cut
    ].copy()
    dq_rows = [
        {"Section": k, "Metric": mk, "Value": str(mv)}
        for k, v in dq_report.items()
        if isinstance(v, dict)
        for mk, mv in v.items()
    ]
    with pd.ExcelWriter(clean_xlsx_path, engine="xlsxwriter") as writer:
        flats_clean.to_excel(writer, sheet_name="Flat_Master_Clean", index=False)
        apps_clean.to_excel(writer, sheet_name="Appliance_Master_Clean", index=False)
        hourly_building_df.to_excel(writer, sheet_name="Hourly_Building_Clean", index=False)
        hourly_flat_recent.to_excel(writer, sheet_name="Hourly_Flat_Recent_30d", index=False)
        reqs_raw.to_excel(writer, sheet_name="Flexible_Device_Requests", index=False)
        pd.DataFrame(dq_rows).to_excel(writer, sheet_name="Data_Cleaning_Summary", index=False)

    return FinalDEResult(
        raw_flat_rows=len(flats_raw),
        raw_appliance_rows=len(apps_raw),
        raw_meter_timestamps=raw_ts_count,
        cleaned_meter_timestamps=len(meter_cleaned_wide),
        hourly_flat_rows=len(hourly_flat_df),
        hourly_building_rows=len(hourly_building_df),
        reconciliation_max_diff_kw=max_diff_kw,
        quality_report_path=dq_path,
    )
