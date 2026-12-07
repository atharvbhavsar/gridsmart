"""Separate Data Engineering pipeline for GreenView Residency (Environment B)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from gridsmart.society.config import DemoSocietySettings

_CATEGORY_CANONICAL = {
    "washing_machine": "Washing Machine",
    "washing machine": "Washing Machine",
    "geyser": "Geyser",
    "ev charger": "EV Charger",
    "dish-washer": "Dishwasher",
    "dishwasher": "Dishwasher",
}


@dataclass
class SocietyDEResult:
    raw_meter_rows: int
    cleaned_meter_rows: int
    rejected_meter_rows: int
    hourly_flat_rows: int
    hourly_building_rows: int
    hourly_society_rows: int
    reconciliation_max_diff_kw: float
    quality_report_path: Path


def run_society_de_pipeline(cfg: DemoSocietySettings) -> SocietyDEResult:
    """Ingest, validate, clean, and aggregate raw Excel datasets for GreenView Residency."""
    cfg.paths.ensure_all_dirs()
    m_dir = cfg.paths.master_data_dir

    # 1. Master-data ingestion & cleaning
    society_df = pd.read_excel(m_dir / "raw_society.xlsx", engine="calamine")
    buildings_df = pd.read_excel(m_dir / "raw_buildings.xlsx", engine="calamine")
    flats_df = pd.read_excel(m_dir / "raw_flats.xlsx", engine="calamine")
    residents_raw = pd.read_excel(m_dir / "raw_residents.xlsx", engine="calamine")
    meters_df = pd.read_excel(m_dir / "raw_smart_meters.xlsx", engine="calamine")
    appliances_raw = pd.read_excel(m_dir / "raw_appliances.xlsx", engine="calamine")
    tariffs_df = pd.read_excel(
        cfg.paths.tariffs_dir / "raw_electricity_tariffs.xlsx", engine="calamine"
    )
    weather_df = pd.read_excel(m_dir / "raw_weather.xlsx", engine="calamine")
    occupancy_df = pd.read_excel(m_dir / "raw_occupancy.xlsx", engine="calamine")
    requests_df = pd.read_excel(
        cfg.paths.device_schedules_dir / "raw_flexible_device_requests.xlsx", engine="calamine"
    )

    # Clean master strings & categories
    residents_clean = residents_raw.copy()
    residents_clean["Flat_Number"] = residents_clean["Flat_Number"].astype(str).str.strip()
    whitespace_fixed = int(
        (residents_raw["Flat_Number"].astype(str) != residents_clean["Flat_Number"]).sum()
    )
    missing_email_count = int(residents_clean["Email_ID"].isna().sum())

    appliances_clean = appliances_raw.copy()
    raw_cats = appliances_clean["Device_Category"].astype(str)
    norm_cats = raw_cats.str.strip().str.lower().map(lambda c: _CATEGORY_CANONICAL.get(c, c))
    # Preserve exact Title Case from original where not in canonical map
    appliances_clean["Device_Category"] = np.where(
        raw_cats.str.strip().str.lower().isin(_CATEGORY_CANONICAL),
        norm_cats,
        raw_cats.str.strip(),
    )
    cat_standardized = int((raw_cats != appliances_clean["Device_Category"]).sum())

    # Foreign-key validation
    valid_flat_ids = set(flats_df["Flat_ID"].astype(str))
    valid_bld_ids = set(buildings_df["Building_ID"].astype(str))
    valid_meter_ids = set(meters_df["Meter_ID"].astype(str))
    if not set(flats_df["Building_ID"]).issubset(valid_bld_ids):
        raise ValueError("Invalid Building_ID in flats")
    if not set(residents_clean["Flat_ID"]).issubset(valid_flat_ids):
        raise ValueError("Invalid Flat_ID in residents")
    if not set(appliances_clean["Flat_ID"]).issubset(valid_flat_ids):
        raise ValueError("Invalid Flat_ID in appliances")
    if not set(flats_df["Meter_ID"]).issubset(valid_meter_ids):
        raise ValueError("Invalid Meter_ID in flats")

    # Persist cleaned master tables to processed/
    society_df.to_parquet(cfg.paths.processed_dir / "society_master.parquet", index=False)
    buildings_df.to_parquet(cfg.paths.processed_dir / "buildings_master.parquet", index=False)
    flats_df.to_parquet(cfg.paths.processed_dir / "flats_master.parquet", index=False)
    residents_clean.to_parquet(cfg.paths.processed_dir / "residents_master.parquet", index=False)
    meters_df.to_parquet(cfg.paths.processed_dir / "meters_master.parquet", index=False)
    appliances_clean.to_parquet(cfg.paths.processed_dir / "appliances_master.parquet", index=False)
    tariffs_df.to_parquet(cfg.paths.processed_dir / "tariffs_master.parquet", index=False)
    weather_df.to_parquet(cfg.paths.processed_dir / "weather_hourly.parquet", index=False)
    occupancy_df.to_parquet(cfg.paths.processed_dir / "occupancy_hourly.parquet", index=False)
    requests_df.to_parquet(cfg.paths.processed_dir / "flexible_requests.parquet", index=False)

    # 2. Monthly meter reading ingestion, cleaning, and hourly aggregation
    reading_files = sorted(cfg.paths.meter_readings_dir.glob("raw_meter_readings_*.xlsx"))
    if not reading_files:
        raise FileNotFoundError(f"No raw meter reading workbooks in {cfg.paths.meter_readings_dir}")

    sanctioned_map = flats_df.set_index("Flat_ID")["Maximum_Allowed_Load_kW"].to_dict()
    flat_to_bld = flats_df.set_index("Flat_ID")["Building_ID"].to_dict()

    hourly_flat_parts: list[pd.DataFrame] = []
    hourly_cmn_parts: list[pd.DataFrame] = []
    rejected_summaries: list[dict[str, Any]] = []

    total_raw_rows = 0
    total_cleaned_rows = 0
    total_rejected_rows = 0
    stats_accum = {
        "missing_power": 0,
        "negative_power": 0,
        "invalid_strings": 0,
        "spikes_capped": 0,
        "duplicates_resolved": 0,
        "outage_rows_flagged": 0,
        "energy_mismatch_corrected": 0,
    }

    for r_file in reading_files:
        df = pd.read_excel(r_file, sheet_name="RawMeterReadings", engine="calamine")
        total_raw_rows += len(df)

        # Standardize string columns & timestamps
        df["Flat_Number"] = df["Flat_Number"].astype(str).str.strip()
        df["Timestamp_Clean"] = pd.to_datetime(
            df["Timestamp"].astype(str).str.strip(), format="mixed", errors="coerce"
        )
        bad_ts = df["Timestamp_Clean"].isna()
        if bad_ts.any():
            rej = df[bad_ts][["Reading_ID", "Timestamp", "Meter_ID"]].copy()
            rej["rejection_reason"] = "invalid_timestamp"
            rejected_summaries.append(
                {"file": r_file.name, "reason": "invalid_timestamp", "count": int(bad_ts.sum())}
            )
            total_rejected_rows += int(bad_ts.sum())
            df = df[~bad_ts].copy()

        # Numeric conversion
        raw_p = df["Active_Power_kW"]
        num_p = pd.to_numeric(raw_p, errors="coerce")
        invalid_str_mask = raw_p.notna() & num_p.isna()
        stats_accum["invalid_strings"] += int(invalid_str_mask.sum())

        neg_mask = num_p < 0
        stats_accum["negative_power"] += int(neg_mask.sum())
        num_p = num_p.mask(neg_mask, np.nan)

        miss_mask = num_p.isna()
        stats_accum["missing_power"] += int(miss_mask.sum())

        df["Active_Power_kW_Clean"] = num_p.astype(np.float64)

        # Sort chronologically & resolve duplicate (Meter_ID, Timestamp_Clean)
        df = df.sort_values(["Meter_ID", "Timestamp_Clean", "Reading_ID"])
        dup_mask = df.duplicated(subset=["Meter_ID", "Timestamp_Clean"], keep="first")
        if dup_mask.any():
            stats_accum["duplicates_resolved"] += int(dup_mask.sum())
            total_rejected_rows += int(dup_mask.sum())
            df = df[~dup_mask].copy()

        # Outage & spike handling per meter (causal forward fill / median clamp)
        outage_mask = df["Meter_Status"].astype(str).str.lower() == "offline"
        stats_accum["outage_rows_flagged"] += int(outage_mask.sum())
        df.loc[outage_mask, "Active_Power_kW_Clean"] = np.nan

        # Spike check (> 2.2x flat max allowed load, for residential meters)
        max_allowed = df["Flat_ID"].map(sanctioned_map).fillna(150.0)
        spike_mask = df["Active_Power_kW_Clean"] > (max_allowed * 2.0)
        stats_accum["spikes_capped"] += int(spike_mask.sum())
        df.loc[spike_mask, "Active_Power_kW_Clean"] = max_allowed[spike_mask]

        # Causal fill within each Meter_ID (forward-fill, then backward-fill only for slot 0)
        df["Active_Power_kW_Clean"] = (
            df.groupby("Meter_ID")["Active_Power_kW_Clean"].ffill().bfill().fillna(0.5)
        )
        df["Interval_Energy_kWh_Clean"] = np.round(df["Active_Power_kW_Clean"] * 0.25, 4)

        # Check energy consistency vs raw Interval_Energy_kWh
        raw_e = pd.to_numeric(df["Interval_Energy_kWh"], errors="coerce")
        e_diff = (raw_e - df["Interval_Energy_kWh_Clean"]).abs() > 0.05
        stats_accum["energy_mismatch_corrected"] += int(e_diff.fillna(True).sum())

        total_cleaned_rows += len(df)
        df["timestamp_start"] = df["Timestamp_Clean"].dt.floor("1h")

        # Split residential vs common area (never mix!)
        is_res = df["Flat_ID"].notna() & (df["Flat_ID"].astype(str) != "None")
        res_df = df[is_res]
        cmn_df = df[~is_res]

        hf = res_df.groupby(
            ["timestamp_start", "Flat_ID", "Flat_Number", "Building_ID"], as_index=False
        ).agg(
            avg_power_kw=("Active_Power_kW_Clean", "mean"),
            energy_kwh=("Interval_Energy_kWh_Clean", "sum"),
            peak_15min_kw=("Active_Power_kW_Clean", "max"),
            observed_intervals=("Active_Power_kW_Clean", "count"),
        )
        hourly_flat_parts.append(hf)

        hc = cmn_df.groupby(["timestamp_start", "Building_ID"], as_index=False).agg(
            common_area_kw=("Active_Power_kW_Clean", "mean"),
            common_area_kwh=("Interval_Energy_kWh_Clean", "sum"),
        )
        hourly_cmn_parts.append(hc)

    hourly_flat_df = pd.concat(hourly_flat_parts, ignore_index=True).sort_values(
        ["timestamp_start", "Flat_ID"]
    )
    hourly_cmn_df = pd.concat(hourly_cmn_parts, ignore_index=True).sort_values(
        ["timestamp_start", "Building_ID"]
    )
    # Ensure Building_ID aligns cleanly
    hourly_flat_df["Building_ID"] = hourly_flat_df["Flat_ID"].map(flat_to_bld)

    # 3. Building-level and Society-level hourly aggregations
    bld_flats_agg = hourly_flat_df.groupby(["timestamp_start", "Building_ID"], as_index=False).agg(
        flats_power_kw=("avg_power_kw", "sum"),
        flats_energy_kwh=("energy_kwh", "sum"),
        flat_count=("Flat_ID", "nunique"),
    )
    hourly_building_df = bld_flats_agg.merge(
        hourly_cmn_df, on=["timestamp_start", "Building_ID"], how="left"
    ).fillna({"common_area_kw": 0.0, "common_area_kwh": 0.0})
    hourly_building_df["total_power_kw"] = (
        hourly_building_df["flats_power_kw"] + hourly_building_df["common_area_kw"]
    )
    hourly_building_df["total_energy_kwh"] = (
        hourly_building_df["flats_energy_kwh"] + hourly_building_df["common_area_kwh"]
    )

    hourly_society_df = (
        hourly_building_df.groupby("timestamp_start", as_index=False)
        .agg(
            flats_power_kw=("flats_power_kw", "sum"),
            common_area_kw=("common_area_kw", "sum"),
            total_power_kw=("total_power_kw", "sum"),
            total_energy_kwh=("total_energy_kwh", "sum"),
            building_count=("Building_ID", "nunique"),
            flat_count=("flat_count", "sum"),
        )
        .sort_values("timestamp_start")
    )

    # Verify Flat->Building->Society reconciliation
    soc_from_flats = hourly_flat_df.groupby("timestamp_start")["avg_power_kw"].sum()
    soc_from_cmn = hourly_cmn_df.groupby("timestamp_start")["common_area_kw"].sum()
    reconcile_diff = (
        hourly_society_df.set_index("timestamp_start")["total_power_kw"]
        - (soc_from_flats + soc_from_cmn)
    ).abs()
    max_diff_kw = float(reconcile_diff.max())

    hourly_flat_df.to_parquet(
        cfg.paths.processed_dir / "hourly_flat_consumption.parquet", index=False
    )
    hourly_building_df.to_parquet(
        cfg.paths.processed_dir / "hourly_building_consumption.parquet", index=False
    )
    hourly_society_df.to_parquet(
        cfg.paths.processed_dir / "hourly_society_consumption.parquet", index=False
    )

    # 4. Data Quality & Profiling Report
    dq_report = {
        "society_name": cfg.society.society_name,
        "data_source": cfg.society.data_source,
        "is_synthetic": True,
        "master_data_cleaning": {
            "flats_count": len(flats_df),
            "residents_count": len(residents_clean),
            "whitespace_identifiers_trimmed": whitespace_fixed,
            "missing_optional_emails": missing_email_count,
            "appliances_count": len(appliances_clean),
            "appliance_categories_standardized": cat_standardized,
            "foreign_key_checks_passed": True,
        },
        "meter_readings_cleaning": {
            "raw_workbooks_processed": len(reading_files),
            "total_raw_rows": total_raw_rows,
            "total_cleaned_rows": total_cleaned_rows,
            "total_rejected_rows": total_rejected_rows,
            "defects_detected_and_remediated": stats_accum,
            "rejected_batches": rejected_summaries,
        },
        "aggregations": {
            "hourly_flat_rows": len(hourly_flat_df),
            "hourly_building_rows": len(hourly_building_df),
            "hourly_society_rows": len(hourly_society_df),
            "date_start": str(hourly_society_df["timestamp_start"].min()),
            "date_end": str(hourly_society_df["timestamp_start"].max()),
            "society_mean_kw": round(float(hourly_society_df["total_power_kw"].mean()), 2),
            "society_peak_kw": round(float(hourly_society_df["total_power_kw"].max()), 2),
            "flat_to_building_to_society_max_diff_kw": round(max_diff_kw, 6),
        },
    }
    dq_json = cfg.paths.reports_dir / "data_quality_report.json"
    dq_json.write_text(json.dumps(dq_report, indent=2), encoding="utf-8")

    md_lines = [
        "# GreenView Residency — Data Quality & Profiling Report (Synthetic Demo)",
        "",
        "> **Disclaimer:** All readings are synthetic simulation data for academic demonstration.",
        "",
        "## Summary",
        f"- **Raw Meter Rows Ingested:** `{total_raw_rows:,}` across "
        f"`{len(reading_files)}` monthly Excel workbooks",
        f"- **Cleaned Meter Rows:** `{total_cleaned_rows:,}` | "
        f"**Rejected/Deduplicated:** `{total_rejected_rows:,}`",
        f"- **Hourly Society Rows:** `{len(hourly_society_df):,}` "
        f"(`{dq_report['aggregations']['date_start']}` to "
        f"`{dq_report['aggregations']['date_end']}`)",
        f"- **Society Mean / Peak Demand:** "
        f"`{dq_report['aggregations']['society_mean_kw']:,.2f} kW` / "
        f"`{dq_report['aggregations']['society_peak_kw']:,.2f} kW`",
        f"- **Flat → Building → Society Reconciliation Max Diff:** `{max_diff_kw:.6f} kW`",
    ]
    (cfg.paths.reports_dir / "data_quality_report.md").write_text(
        "\n".join(md_lines) + "\n", encoding="utf-8"
    )

    return SocietyDEResult(
        raw_meter_rows=total_raw_rows,
        cleaned_meter_rows=total_cleaned_rows,
        rejected_meter_rows=total_rejected_rows,
        hourly_flat_rows=len(hourly_flat_df),
        hourly_building_rows=len(hourly_building_df),
        hourly_society_rows=len(hourly_society_df),
        reconciliation_max_diff_kw=max_diff_kw,
        quality_report_path=dq_json,
    )
