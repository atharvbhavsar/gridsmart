"""Bottom-up 15-min meter readings, appliance sessions, defects, and raw Excel exporter."""

from __future__ import annotations

import hashlib
import json
import zipfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xlsxwriter

from gridsmart.society.config import DemoSocietySettings
from gridsmart.society.master_generator import MasterDataBundle


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _write_df_xlsx_fast(path: Path, sheet_name: str, df: pd.DataFrame) -> None:
    """Memory-efficient constant_memory Excel writer supporting NaNs and strings."""
    tmpdir = Path("data/demo_society/interim/xlsx_tmp")
    tmpdir.mkdir(parents=True, exist_ok=True)
    wb = xlsxwriter.Workbook(
        str(path),
        {"constant_memory": True, "nan_inf_to_errors": True, "tmpdir": str(tmpdir)},
    )
    ws = wb.add_worksheet(sheet_name[:31])
    ws.write_row(0, 0, df.columns.tolist())
    # Replace NaNs with None once in vectorized fashion, then iterate via zip
    clean_cols = [df[c].where(df[c].notna(), None).tolist() for c in df.columns]
    for r_idx, row_tuple in enumerate(zip(*clean_cols, strict=False), start=1):
        ws.write_row(r_idx, 0, row_tuple)
    wb.close()


def _write_xlsx_worker(task: tuple[str, str, pd.DataFrame]) -> tuple[str, int, str]:
    path_str, sheet_name, df = task
    path = Path(path_str)
    _write_df_xlsx_fast(path, sheet_name, df)
    return path_str, int(path.stat().st_size), _sha256_file(path)


@dataclass
class SocietyGenerationResult:
    index_path: Path
    zip_path: Path
    anomaly_manifest_path: Path
    clean_latent_hourly_path: Path
    monthly_reading_workbooks: list[Path]
    monthly_schedule_workbooks: list[Path]
    requests_path: Path
    total_raw_meter_rows: int
    total_device_operations: int
    total_injected_defects: int


def generate_and_export_society_timeseries(
    bundle: MasterDataBundle,
    cfg: DemoSocietySettings,
) -> SocietyGenerationResult:
    """Generate bottom-up appliance sessions & 15-min meter readings (2024-01 to 2026-05)."""
    cfg.paths.ensure_all_dirs()
    rng = np.random.default_rng(cfg.society.random_seed + 101)
    soc = cfg.society

    flats_df = bundle.flats_df.copy()
    apps_clean = bundle.clean_appliances_df.copy()
    weather_df = bundle.weather_df.copy()
    weather_df["ts"] = pd.to_datetime(weather_df["Timestamp"])
    weather_hourly = weather_df.set_index("ts")["Temperature_C"]

    flat_ids = flats_df["Flat_ID"].tolist()
    flat_nums = flats_df["Flat_Number"].tolist()
    bld_ids = flats_df["Building_ID"].tolist()
    meter_ids = flats_df["Meter_ID"].tolist()
    flat_types = flats_df["Flat_Type"].tolist()
    occupants = flats_df["Number_of_Occupants"].to_numpy(dtype=np.float64)
    sanctioned_kws = flats_df["Sanctioned_Load_kW"].to_numpy(dtype=np.float64)
    n_flats = len(flat_ids)
    flat_idx_map = {fid: i for i, fid in enumerate(flat_ids)}

    # Flat-specific heterogeneous parameters
    base_scale = np.where(
        np.array(flat_types) == "1 BHK", 0.34, np.where(np.array(flat_types) == "2 BHK", 0.56, 0.82)
    ) * rng.uniform(0.84, 1.18, n_flats)
    morning_shift = rng.uniform(-0.75, 0.75, n_flats)
    evening_shift = rng.uniform(-0.75, 0.75, n_flats)
    weekend_affinity = rng.uniform(0.95, 1.25, n_flats)
    ac_counts = (
        apps_clean[apps_clean["Device_Name"] == "Air Conditioner"]
        .groupby("Flat_ID")["Device_Quantity"]
        .sum()
        .reindex(flat_ids, fill_value=0)
        .to_numpy(dtype=np.float64)
    )

    flex_apps = apps_clean[apps_clean["Is_Flexible"]].copy().reset_index(drop=True)
    flex_by_flat: dict[int, list[dict[str, Any]]] = {}
    for row in flex_apps.to_dict(orient="records"):
        flex_by_flat.setdefault(flat_idx_map[row["Flat_ID"]], []).append(row)

    all_days = pd.date_range(start=soc.start_date, end=soc.end_date, freq="1D")
    all_15m = pd.date_range(
        start=f"{soc.start_date} 00:00:00",
        end=f"{soc.end_date} 23:45:00",
        freq="15min",
    )
    n_15m = len(all_15m)

    # 1. Generate bottom-up flexible appliance sessions & 15-min flexible power matrix
    flex_power_15m = np.zeros((n_15m, n_flats), dtype=np.float32)
    op_records_by_month: dict[str, list[dict[str, Any]]] = {}
    op_counter = 1
    ts_to_pos = {ts: idx for idx, ts in enumerate(all_15m)}

    for day_ts in all_days:
        ym = day_ts.strftime("%Y-%m")
        m_ops = op_records_by_month.setdefault(ym, [])
        is_wknd = day_ts.dayofweek >= 5
        day_str = day_ts.strftime("%Y-%m-%d")

        for f_i in range(n_flats):
            for dev in flex_by_flat.get(f_i, []):
                cat = dev["Device_Category"]
                # Realistic usage probability per day
                if cat == "Geyser":
                    prob = 0.88 if day_ts.month in (11, 12, 1, 2) else 0.68
                    start_hr = int(
                        np.clip(round(7.0 + morning_shift[f_i] + rng.normal(0, 0.8)), 5, 9)
                    )
                elif cat == "Washing Machine":
                    prob = 0.62 if is_wknd else 0.36
                    start_hr = int(
                        np.clip(
                            round(
                                (10.0 if is_wknd else 18.5)
                                + evening_shift[f_i]
                                + rng.normal(0, 1.0)
                            ),
                            7,
                            21,
                        )
                    )
                elif cat == "Dishwasher":
                    prob = 0.58
                    start_hr = int(np.clip(round(21.0 + rng.normal(0, 0.7)), 19, 22))
                else:  # EV Charger
                    prob = 0.52
                    start_hr = int(
                        np.clip(round(19.0 + evening_shift[f_i] + rng.normal(0, 0.8)), 18, 22)
                    )

                if rng.random() > prob:
                    continue

                dur_h = float(dev["Typical_Operating_Duration_Hours"])
                n_slots = max(1, int(round(dur_h * 4)))
                start_ts = day_ts + timedelta(hours=start_hr)
                end_ts = start_ts + timedelta(minutes=15 * n_slots)
                power_kw = float(dev["Typical_Operating_Power_kW"]) * float(rng.uniform(0.95, 1.05))
                energy_kwh = round(power_kw * dur_h, 3)

                for s in range(n_slots):
                    slot_ts = start_ts + timedelta(minutes=15 * s)
                    pos = ts_to_pos.get(slot_ts)
                    if pos is not None:
                        flex_power_15m[pos, f_i] += power_kw

                m_ops.append(
                    {
                        "Operation_ID": f"OP_{op_counter:07d}",
                        "Date": day_str,
                        "Flat_ID": flat_ids[f_i],
                        "Flat_Number": flat_nums[f_i],
                        "Device_ID": dev["Device_ID"],
                        "Device_Name": dev["Device_Name"],
                        "Device_Category": dev["Device_Category"],
                        "Original_Start_Timestamp": start_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Original_End_Timestamp": end_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Operating_Duration_Hours": dur_h,
                        "Average_Power_kW": round(power_kw, 3),
                        "Energy_Consumed_kWh": energy_kwh,
                        "Is_Flexible": True,
                        "Is_Interruptible": bool(dev["Is_Interruptible"]),
                        "Operation_Status": "completed",
                        "Data_Source": soc.data_source,
                        "Is_Synthetic": True,
                    }
                )
                op_counter += 1

    # 2. Generate background household load (non-flexible appliances + occupancy + weather)
    hr_float = (
        all_15m.hour.to_numpy(dtype=np.float64) + all_15m.minute.to_numpy(dtype=np.float64) / 60.0
    )
    is_wknd_15m = (all_15m.dayofweek >= 5).astype(np.float64)
    # Shared society-level day/weather shock so flats correlate naturally
    temp_15m = weather_hourly.reindex(all_15m.floor("1h")).to_numpy(dtype=np.float64)
    shared_day_shock = np.repeat(rng.normal(1.0, 0.06, len(all_days)), 96)[:n_15m]

    bg_power_15m = np.zeros((n_15m, n_flats), dtype=np.float32)
    for f_i in range(n_flats):
        morn_peak = np.exp(-0.5 * ((hr_float - (8.0 + morning_shift[f_i])) / 1.6) ** 2)
        eve_peak = np.exp(-0.5 * ((hr_float - (20.2 + evening_shift[f_i])) / 2.2) ** 2)
        day_base = (
            base_scale[f_i]
            * (0.45 + 0.50 * morn_peak + 0.92 * eve_peak)
            * np.where(is_wknd_15m > 0.5, weekend_affinity[f_i], 1.0)
            * (0.90 + 0.04 * occupants[f_i])
        )
        # AC thermal response above 25C (strongest afternoon & late evening)
        ac_drive = np.maximum(0.0, (temp_15m - 25.0) / 10.0) * (
            0.35 + 0.65 * np.exp(-0.5 * ((hr_float - 16.5) / 5.0) ** 2)
        )
        ac_kw = ac_counts[f_i] * 0.72 * ac_drive
        noise = rng.normal(1.0, 0.07, n_15m)
        flat_bg = np.clip(
            (day_base + ac_kw) * shared_day_shock * noise, 0.12, sanctioned_kws[f_i] * 0.88
        )
        bg_power_15m[:, f_i] = flat_bg.astype(np.float32)

    total_power_15m = bg_power_15m + flex_power_15m

    # Common-area 15-min demand (4 buildings: elevators, corridor lights, water pumps)
    cmn_power_15m = np.zeros((n_15m, len(soc.buildings)), dtype=np.float32)
    for b_i in range(len(soc.buildings)):
        pump_pulse = 6.5 * np.exp(-0.5 * ((hr_float - 7.0) / 1.2) ** 2)
        eve_lights = 8.2 * ((hr_float >= 18.0) | (hr_float <= 6.0)).astype(np.float64)
        lift_load = (
            4.5
            + 3.8 * np.exp(-0.5 * ((hr_float - 9.0) / 2.0) ** 2)
            + 4.2 * np.exp(-0.5 * ((hr_float - 19.5) / 2.0) ** 2)
        )
        cmn_power_15m[:, b_i] = (
            (pump_pulse + eve_lights + lift_load) * rng.normal(1.0, 0.05, n_15m)
        ).astype(np.float32)

    # 3. Save clean latent hourly truth (for QA verification & zero double-counting validation)
    hourly_idx = all_15m.floor("1h")
    clean_hourly_df = pd.DataFrame(
        {
            "timestamp_start": hourly_idx,
            "background_kw": bg_power_15m.sum(axis=1),
            "flexible_kw": flex_power_15m.sum(axis=1),
            "flats_total_kw": total_power_15m.sum(axis=1),
            "common_area_kw": cmn_power_15m.sum(axis=1),
        }
    )
    clean_hourly_agg = (
        clean_hourly_df.groupby("timestamp_start", as_index=False)
        .mean()
        .assign(
            society_total_kw=lambda d: d["flats_total_kw"] + d["common_area_kw"],
            energy_kwh=lambda d: d["flats_total_kw"] + d["common_area_kw"],
        )
    )
    clean_latent_path = cfg.paths.interim_dir / "clean_latent_hourly_truth.parquet"
    clean_hourly_agg.to_parquet(clean_latent_path, index=False)

    # 4. Export Dataset H (device ops) & Dataset G (raw meter readings)
    all_anomalies: list[dict[str, Any]] = list(bundle.defect_records)
    index_entries: list[dict[str, Any]] = []
    reading_workbooks: list[Path] = []
    schedule_workbooks: list[Path] = []
    total_meter_rows = 0
    total_ops = 0
    reading_counter = 1

    # Add master workbooks to index
    for mp in sorted(cfg.paths.master_data_dir.glob("*.xlsx")) + sorted(
        cfg.paths.tariffs_dir.glob("*.xlsx")
    ):
        tmp_df = pd.read_excel(mp)
        index_entries.append(
            {
                "File_Name": mp.name,
                "Relative_Path": str(mp.relative_to(cfg.paths.root_dir)).replace("\\", "/"),
                "Dataset_Type": "master_or_tariff",
                "Start_Timestamp": soc.start_date,
                "End_Timestamp": soc.end_date,
                "Record_Count": int(len(tmp_df)),
                "Unique_Flat_Count": int(tmp_df["Flat_ID"].nunique()) if "Flat_ID" in tmp_df else 0,
                "Meter_Count": int(tmp_df["Meter_ID"].nunique()) if "Meter_ID" in tmp_df else 0,
                "File_Size_Bytes": int(mp.stat().st_size),
                "SHA256_Checksum": _sha256_file(mp),
                "Data_Source": soc.data_source,
                "Is_Synthetic": True,
            }
        )

    months = sorted(op_records_by_month.keys())
    month_mask_series = all_15m.strftime("%Y-%m")
    pending_writes: list[tuple[str, str, pd.DataFrame, dict[str, Any]]] = []

    for ym in months:
        # 4a. Export monthly appliance operation history
        ops_df = pd.DataFrame(op_records_by_month[ym])
        sched_path = (
            cfg.paths.device_schedules_dir / f"raw_device_operation_{ym.replace('-', '_')}.xlsx"
        )
        schedule_workbooks.append(sched_path)
        total_ops += len(ops_df)
        pending_writes.append(
            (
                str(sched_path),
                "DeviceOperations",
                ops_df,
                {
                    "File_Name": sched_path.name,
                    "Relative_Path": str(sched_path.relative_to(cfg.paths.root_dir)).replace(
                        "\\", "/"
                    ),
                    "Dataset_Type": "device_operation_history",
                    "Start_Timestamp": f"{ym}-01 00:00:00",
                    "End_Timestamp": ops_df["Original_End_Timestamp"].max() if len(ops_df) else ym,
                    "Record_Count": int(len(ops_df)),
                    "Unique_Flat_Count": int(ops_df["Flat_ID"].nunique()) if len(ops_df) else 0,
                    "Meter_Count": 0,
                    "Data_Source": soc.data_source,
                    "Is_Synthetic": True,
                },
            )
        )

        # 4b. Build monthly raw 15-min meter readings (200 flats + 4 common meters)
        m_positions = np.where(month_mask_series == ym)[0]
        m_ts = all_15m[m_positions]
        n_m = len(m_ts)
        ts_str_arr = m_ts.strftime("%Y-%m-%d %H:%M:%S").to_numpy()

        # Vectorized flat expansion: repeat timestamps per flat
        n_res_rows = n_m * n_flats
        res_power = total_power_15m[m_positions, :].reshape(-1).astype(np.float64)
        res_ts = np.repeat(ts_str_arr, n_flats)
        res_bld = np.tile(np.array(bld_ids), n_m)
        res_fid = np.tile(np.array(flat_ids), n_m)
        res_fnum = np.tile(np.array(flat_nums), n_m)
        res_mid = np.tile(np.array(meter_ids), n_m)

        # Common-area expansion
        n_cmn = len(soc.buildings)
        cmn_power = cmn_power_15m[m_positions, :].reshape(-1).astype(np.float64)
        cmn_ts = np.repeat(ts_str_arr, n_cmn)
        cmn_bld = np.tile(np.array([f"BLD_{b}" for b in soc.buildings]), n_m)
        cmn_fid = np.array([None] * (n_m * n_cmn), dtype=object)
        cmn_fnum = np.tile(np.array([f"{b}-COMMON" for b in soc.buildings]), n_m)
        cmn_mid = np.tile(np.array([f"CMN_MTR_{b}" for b in soc.buildings]), n_m)

        all_p = np.concatenate([res_power, cmn_power])
        n_tot = len(all_p)
        voltages = np.round(230.0 + rng.normal(0.0, 2.8, n_tot), 1)
        pfs = np.round(np.clip(0.95 + rng.normal(0.0, 0.02, n_tot), 0.85, 0.99), 3)
        currents = np.round((all_p * 1000.0) / (voltages * pfs), 2)
        energies = np.round(all_p * 0.25, 4)

        df_m = pd.DataFrame(
            {
                "Reading_ID": [f"RD_{reading_counter + i:09d}" for i in range(n_tot)],
                "Timestamp": np.concatenate([res_ts, cmn_ts]),
                "Society_ID": soc.society_id,
                "Building_ID": np.concatenate([res_bld, cmn_bld]),
                "Flat_ID": np.concatenate([np.array(res_fid, dtype=object), cmn_fid]),
                "Flat_Number": np.concatenate([res_fnum, cmn_fnum]),
                "Meter_ID": np.concatenate([res_mid, cmn_mid]),
                "Active_Power_kW": np.round(all_p, 4).astype(object),
                "Interval_Energy_kWh": energies.astype(object),
                "Voltage_V": voltages,
                "Current_A": currents,
                "Power_Factor": pfs,
                "Meter_Status": "active",
                "Reading_Status": "ok",
                "Data_Source": soc.data_source,
                "Is_Synthetic": True,
            }
        )
        reading_counter += n_tot

        # Inject controlled raw-data defects on residential rows ONLY (reversible/recoverable)
        # 1) Missing readings (NaN), 2) Negative power, 3) Invalid strings, 4) Spikes,
        # 5) Meter outage streak, 6) Inconsistent date format, 7) Whitespace in Flat_Number,
        # 8) Duplicates (exact + conflicting), 9) Dropped rows, 10) Out-of-order swap
        res_limit = n_res_rows
        miss_idx = rng.choice(res_limit, size=min(40, res_limit), replace=False)
        for ix in miss_idx:
            df_m.iat[int(ix), 7] = np.nan
            df_m.iat[int(ix), 8] = np.nan
            df_m.iat[int(ix), 13] = "missing"
        all_anomalies.append({"month": ym, "defect": "missing_readings", "count": len(miss_idx)})

        neg_idx = rng.choice(res_limit, size=10, replace=False)
        for ix in neg_idx:
            df_m.iat[int(ix), 7] = round(float(-rng.uniform(0.5, 3.8)), 3)
        all_anomalies.append({"month": ym, "defect": "negative_power", "count": 10})

        str_idx = rng.choice(res_limit, size=10, replace=False)
        for ix in str_idx:
            df_m.iat[int(ix), 7] = "ERR_READ" if rng.random() < 0.5 else "N/A"
        all_anomalies.append({"month": ym, "defect": "invalid_numeric_string", "count": 10})

        spike_idx = rng.choice(res_limit, size=12, replace=False)
        for ix in spike_idx:
            df_m.iat[int(ix), 7] = round(float(rng.uniform(28.0, 46.0)), 3)
            df_m.iat[int(ix), 8] = round(float(df_m.iat[int(ix), 7]) * 0.25, 4)
        all_anomalies.append({"month": ym, "defect": "unusual_demand_spike", "count": 12})

        # Outage streak (4 consecutive readings for one meter)
        out_start = int(rng.integers(0, max(1, res_limit - n_flats * 5)))
        for k in range(4):
            pos = out_start + k * n_flats
            if pos < res_limit:
                df_m.iat[pos, 7] = 0.0
                df_m.iat[pos, 8] = 0.0
                df_m.iat[pos, 12] = "offline"
                df_m.iat[pos, 13] = "meter_outage"
        all_anomalies.append({"month": ym, "defect": "meter_outage_streak", "count": 4})

        # Slash date format + whitespace
        slash_idx = rng.choice(res_limit, size=10, replace=False)
        for ix in slash_idx:
            df_m.iat[int(ix), 1] = str(df_m.iat[int(ix), 1]).replace("-", "/")
        ws_idx = rng.choice(res_limit, size=10, replace=False)
        for ix in ws_idx:
            df_m.iat[int(ix), 5] = f" {df_m.iat[int(ix), 5]} "

        # Exact + conflicting duplicates & dropped intervals
        drop_rows = rng.choice(res_limit, size=4, replace=False)
        dup_rows = rng.choice(res_limit, size=6, replace=False)
        dup_df = df_m.iloc[dup_rows].copy()
        for k in range(min(3, len(dup_df))):
            val = dup_df.iloc[k]["Active_Power_kW"]
            if isinstance(val, (int, float)) and not np.isnan(val):
                dup_df.iat[k, 7] = round(float(val) * 1.4 + 0.5, 4)
        df_m = df_m.drop(index=drop_rows).reset_index(drop=True)
        df_m = pd.concat([df_m, dup_df], ignore_index=True)

        # Out-of-order swap on 2 rows
        if len(df_m) > 25:
            r_a = df_m.iloc[20].copy()
            df_m.iloc[20] = df_m.iloc[21]
            df_m.iloc[21] = r_a

        all_anomalies.append(
            {
                "month": ym,
                "defect": "structural_drops_dups_swaps_format",
                "dropped": 4,
                "duplicates": 6,
                "swaps": 1,
            }
        )

        # Check Excel 1,048,576 row limit (never truncate)
        max_excel_rows = 1_048_500
        parts = [df_m.iloc[i : i + max_excel_rows] for i in range(0, len(df_m), max_excel_rows)]
        for p_idx, part_df in enumerate(parts, start=1):
            suffix = "" if len(parts) == 1 else f"_part{p_idx}"
            wb_path = (
                cfg.paths.meter_readings_dir
                / f"raw_meter_readings_{ym.replace('-', '_')}{suffix}.xlsx"
            )
            reading_workbooks.append(wb_path)
            total_meter_rows += len(part_df)
            pending_writes.append(
                (
                    str(wb_path),
                    "RawMeterReadings",
                    part_df,
                    {
                        "File_Name": wb_path.name,
                        "Relative_Path": str(wb_path.relative_to(cfg.paths.root_dir)).replace(
                            "\\", "/"
                        ),
                        "Dataset_Type": "raw_meter_readings",
                        "Start_Timestamp": f"{ym}-01 00:00:00",
                        "End_Timestamp": ts_str_arr[-1],
                        "Record_Count": int(len(part_df)),
                        "Unique_Flat_Count": n_flats,
                        "Meter_Count": n_flats + n_cmn,
                        "Data_Source": soc.data_source,
                        "Is_Synthetic": True,
                    },
                )
            )

    print(
        f"Writing {len(pending_writes)} monthly Excel workbooks across 4 worker processes...",
        flush=True,
    )
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_write_xlsx_worker, [(p, s, d) for p, s, d, _ in pending_writes]))
    for (_p, _s, _d, meta), (_p_out, fsize, sha) in zip(pending_writes, results, strict=True):
        meta["File_Size_Bytes"] = fsize
        meta["SHA256_Checksum"] = sha
        index_entries.append(meta)
        print(f"Exported {meta['File_Name']} ({fsize / (1024 * 1024):.1f} MB)", flush=True)

    # 5. Dataset I — Flexible-device scheduling requests (for active demo dates incl. overnight)
    req_rows: list[dict[str, Any]] = []
    req_counter = 1
    demo_req_dates = ["2026-05-15", "2026-05-30", "2026-05-31", "2026-06-01"]
    res_lookup = bundle.clean_residents_df.set_index("Flat_ID").to_dict(orient="index")

    for req_date in demo_req_dates:
        base_dt = pd.Timestamp(f"{req_date} 00:00:00")
        for f_i in range(n_flats):
            res_info = res_lookup[flat_ids[f_i]]
            consent = bool(res_info["Optimization_Consent"])
            for dev in flex_by_flat.get(f_i, []):
                cat = dev["Device_Category"]
                dur_h = float(dev["Typical_Operating_Duration_Hours"])
                power_kw = float(dev["Typical_Operating_Power_kW"])
                if cat == "Geyser":
                    orig_start = base_dt + timedelta(hours=7)
                    early_ts = base_dt + timedelta(hours=4)
                    late_ts = base_dt + timedelta(hours=10)
                elif cat == "Washing Machine":
                    orig_start = base_dt + timedelta(hours=18)
                    early_ts = base_dt + timedelta(hours=6)
                    late_ts = base_dt + timedelta(hours=23)
                elif cat == "Dishwasher":
                    orig_start = base_dt + timedelta(hours=20)
                    early_ts = base_dt + timedelta(hours=12)
                    late_ts = base_dt + timedelta(hours=24)
                else:  # EV Charger crossing midnight!
                    orig_start = base_dt + timedelta(hours=19)
                    early_ts = base_dt + timedelta(hours=18)
                    late_ts = base_dt + timedelta(hours=31)  # Next day 07:00

                req_rows.append(
                    {
                        "Request_ID": f"REQ_{req_counter:06d}",
                        "Request_Date": req_date,
                        "Flat_ID": flat_ids[f_i],
                        "Flat_Number": flat_nums[f_i],
                        "Resident_ID": res_info["Resident_ID"],
                        "Device_ID": dev["Device_ID"],
                        "Device_Name": dev["Device_Name"],
                        "Original_Start_Timestamp": orig_start.strftime("%Y-%m-%d %H:%M:%S"),
                        "Required_Operating_Duration_Hours": dur_h,
                        "Required_Energy_kWh": round(power_kw * dur_h, 3),
                        "Earliest_Available_Timestamp": early_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Latest_Completion_Timestamp": late_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Is_Interruptible": bool(dev["Is_Interruptible"]),
                        "Priority": int(dev["Priority"]),
                        "Resident_Consent": consent,
                        "Request_Status": "pending_optimization" if consent else "opted_out",
                    }
                )
                req_counter += 1

    requests_df = pd.DataFrame(req_rows)
    requests_path = cfg.paths.device_schedules_dir / "raw_flexible_device_requests.xlsx"
    _write_df_xlsx_fast(requests_path, "FlexibleDeviceRequests", requests_df)
    index_entries.append(
        {
            "File_Name": requests_path.name,
            "Relative_Path": str(requests_path.relative_to(cfg.paths.root_dir)).replace("\\", "/"),
            "Dataset_Type": "flexible_device_requests",
            "Start_Timestamp": demo_req_dates[0],
            "End_Timestamp": demo_req_dates[-1],
            "Record_Count": int(len(requests_df)),
            "Unique_Flat_Count": n_flats,
            "Meter_Count": 0,
            "File_Size_Bytes": int(requests_path.stat().st_size),
            "SHA256_Checksum": _sha256_file(requests_path),
            "Data_Source": soc.data_source,
            "Is_Synthetic": True,
        }
    )

    # 6. Private anomaly manifest & dataset index workbook & ZIP archive
    anomaly_manifest_path = cfg.paths.metadata_dir / "private_anomaly_manifest.json"
    anomaly_manifest_path.write_text(
        json.dumps(
            {
                "seed": soc.random_seed,
                "total_defect_batches": len(all_anomalies),
                "note": "Private QA manifest — NOT provided to the cleaning pipeline.",
                "defects": all_anomalies,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    index_path = cfg.paths.metadata_dir / "GridSmart_Demo_Dataset_Index.xlsx"
    pd.DataFrame(index_entries).to_excel(index_path, index=False, sheet_name="DatasetIndex")

    zip_path = cfg.paths.raw_dir / "GridSmart_Demo_Raw_Excel_2024_2026.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fpath in (
            sorted(cfg.paths.master_data_dir.glob("*.xlsx"))
            + sorted(cfg.paths.tariffs_dir.glob("*.xlsx"))
            + schedule_workbooks
            + [requests_path]
            + reading_workbooks
            + [index_path]
        ):
            zf.write(fpath, arcname=fpath.relative_to(cfg.paths.root_dir))

    return SocietyGenerationResult(
        index_path=index_path,
        zip_path=zip_path,
        anomaly_manifest_path=anomaly_manifest_path,
        clean_latent_hourly_path=clean_latent_path,
        monthly_reading_workbooks=reading_workbooks,
        monthly_schedule_workbooks=schedule_workbooks,
        requests_path=requests_path,
        total_raw_meter_rows=total_meter_rows,
        total_device_operations=total_ops,
        total_injected_defects=len(all_anomalies),
    )
