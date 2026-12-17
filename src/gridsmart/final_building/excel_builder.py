"""Single-workbook raw Excel generator for GreenView Residency (1 building, 200 flats)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xlsxwriter

from gridsmart.final_building.config import FinalBuildingSettings

_FIRST_NAMES = [
    "Aarav",
    "Aditi",
    "Akash",
    "Ananya",
    "Arjun",
    "Bhavna",
    "Chirag",
    "Deepak",
    "Divya",
    "Esha",
    "Farhan",
    "Gaurav",
    "Harsh",
    "Isha",
    "Jatin",
    "Kavita",
    "Karan",
    "Lakshmi",
    "Manish",
    "Meera",
    "Nikhil",
    "Neha",
    "Omkar",
    "Pooja",
    "Pranav",
    "Priya",
    "Rahul",
    "Rashi",
    "Rohan",
    "Sakshi",
    "Sameer",
    "Shreya",
    "Siddharth",
    "Sneha",
    "Suresh",
    "Tanvi",
    "Varun",
    "Vidya",
    "Vikram",
    "Zoya",
]
_LAST_NAMES = [
    "Sharma",
    "Patel",
    "Kulkarni",
    "Deshmukh",
    "Nair",
    "Iyer",
    "Verma",
    "Gupta",
    "Joshi",
    "Mehta",
    "Reddy",
    "Rao",
    "Singh",
    "Chauhan",
    "Malhotra",
    "Bansal",
    "Kapoor",
    "Menon",
    "Das",
    "Bose",
    "Agarwal",
    "Kamble",
    "Pawar",
    "Shetty",
]

_APPLIANCE_SPECS: dict[str, dict[str, Any]] = {
    "Refrigerator": {
        "cat": "Refrigerator",
        "rated": 0.22,
        "typ": 0.14,
        "standby": 0.02,
        "dur": 24.0,
        "flex": False,
        "inter": False,
        "early": "00:00",
        "late": "24:00",
        "pref": "00:00",
        "prio": 1,
    },
    "Ceiling Fan": {
        "cat": "Fan",
        "rated": 0.075,
        "typ": 0.065,
        "standby": 0.0,
        "dur": 12.0,
        "flex": False,
        "inter": False,
        "early": "00:00",
        "late": "24:00",
        "pref": "08:00",
        "prio": 1,
    },
    "LED Lighting": {
        "cat": "Lighting",
        "rated": 0.055,
        "typ": 0.045,
        "standby": 0.0,
        "dur": 7.0,
        "flex": False,
        "inter": False,
        "early": "06:00",
        "late": "23:00",
        "pref": "18:00",
        "prio": 1,
    },
    "Wi-Fi Router": {
        "cat": "Networking",
        "rated": 0.015,
        "typ": 0.012,
        "standby": 0.01,
        "dur": 24.0,
        "flex": False,
        "inter": False,
        "early": "00:00",
        "late": "24:00",
        "pref": "00:00",
        "prio": 1,
    },
    "Television": {
        "cat": "Entertainment",
        "rated": 0.14,
        "typ": 0.11,
        "standby": 0.005,
        "dur": 4.0,
        "flex": False,
        "inter": False,
        "early": "07:00",
        "late": "23:00",
        "pref": "19:00",
        "prio": 2,
    },
    "Laptop": {
        "cat": "Computing",
        "rated": 0.065,
        "typ": 0.045,
        "standby": 0.005,
        "dur": 6.0,
        "flex": False,
        "inter": False,
        "early": "08:00",
        "late": "22:00",
        "pref": "10:00",
        "prio": 2,
    },
    "Desktop Computer": {
        "cat": "Computing",
        "rated": 0.22,
        "typ": 0.16,
        "standby": 0.01,
        "dur": 5.0,
        "flex": False,
        "inter": False,
        "early": "09:00",
        "late": "22:00",
        "pref": "14:00",
        "prio": 2,
    },
    "Water Purifier": {
        "cat": "Kitchen",
        "rated": 0.06,
        "typ": 0.05,
        "standby": 0.004,
        "dur": 2.0,
        "flex": False,
        "inter": False,
        "early": "06:00",
        "late": "22:00",
        "pref": "07:00",
        "prio": 1,
    },
    "Air Conditioner": {
        "cat": "HVAC",
        "rated": 1.50,
        "typ": 1.25,
        "standby": 0.01,
        "dur": 4.0,
        "flex": False,
        "inter": False,
        "early": "12:00",
        "late": "24:00",
        "pref": "21:00",
        "prio": 2,
    },
    "Microwave Oven": {
        "cat": "Kitchen",
        "rated": 1.20,
        "typ": 1.10,
        "standby": 0.003,
        "dur": 0.5,
        "flex": False,
        "inter": False,
        "early": "07:00",
        "late": "22:00",
        "pref": "19:00",
        "prio": 2,
    },
    "Induction Cooktop": {
        "cat": "Kitchen",
        "rated": 1.80,
        "typ": 1.40,
        "standby": 0.002,
        "dur": 1.0,
        "flex": False,
        "inter": False,
        "early": "07:00",
        "late": "22:00",
        "pref": "19:00",
        "prio": 1,
    },
    "Washing Machine": {
        "cat": "Washing Machine",
        "rated": 1.60,
        "typ": 1.40,
        "standby": 0.005,
        "dur": 2.0,
        "flex": True,
        "inter": False,
        "early": "06:00",
        "late": "23:00",
        "pref": "18:00",
        "prio": 3,
    },
    "Water Heater": {
        "cat": "Water Heater",
        "rated": 2.00,
        "typ": 1.80,
        "standby": 0.0,
        "dur": 1.0,
        "flex": True,
        "inter": False,
        "early": "04:00",
        "late": "10:00",
        "pref": "07:00",
        "prio": 2,
    },
    "Dishwasher": {
        "cat": "Dishwasher",
        "rated": 1.50,
        "typ": 1.30,
        "standby": 0.004,
        "dur": 2.0,
        "flex": True,
        "inter": False,
        "early": "12:00",
        "late": "24:00",
        "pref": "21:00",
        "prio": 3,
    },
    "EV Charger": {
        "cat": "EV Charger",
        "rated": 3.30,
        "typ": 3.20,
        "standby": 0.01,
        "dur": 3.0,
        "flex": True,
        "inter": True,
        "early": "18:00",
        "late": "07:00",
        "pref": "19:00",
        "prio": 3,
    },
}


@dataclass
class FinalDatasetBuildResult:
    workbook_path: Path
    file_size_bytes: int
    sha256_checksum: str
    worksheet_names: list[str]
    flat_count: int
    appliance_count: int
    meter_row_count: int
    appliance_session_count: int
    request_count: int
    defect_count: int
    anomaly_manifest_path: Path
    clean_latent_path: Path


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _write_df_to_ws(ws: Any, df: pd.DataFrame) -> None:
    ws.write_row(0, 0, df.columns.tolist())
    clean_cols = [df[c].where(df[c].notna(), None).tolist() for c in df.columns]
    for r_idx, row_tuple in enumerate(zip(*clean_cols, strict=False), start=1):
        ws.write_row(r_idx, 0, row_tuple)


def build_final_raw_excel_dataset(cfg: FinalBuildingSettings) -> FinalDatasetBuildResult:
    """Build single combined raw Excel workbook GridSmart_Final_Raw_Dataset.xlsx."""
    cfg.paths.ensure_dirs()
    b = cfg.building
    rng = np.random.default_rng(b.random_seed)
    anomalies: list[dict[str, Any]] = []

    # 1. Generate 200 Flats (20 floors x 10 flats: 101-110 .. 2001-2010) & Appliances
    flat_rows: list[dict[str, Any]] = []
    app_rows: list[dict[str, Any]] = []
    app_counter = 1
    flat_seq = 0

    for floor in range(1, b.floors + 1):
        for unit in range(1, b.flats_per_floor + 1):
            flat_seq += 1
            flat_num = f"{floor}{unit:02d}"
            flat_id = f"FLT_{flat_num}"
            meter_id = f"MTR_{flat_num}"
            fname = _FIRST_NAMES[(flat_seq * 7 + floor) % len(_FIRST_NAMES)]
            lname = _LAST_NAMES[(flat_seq * 3 + unit) % len(_LAST_NAMES)]

            r = rng.random()
            if r < 0.22:
                flat_type = "1 BHK"
                house_sqft = int(rng.integers(480, 740))
                rooms, beds, baths = 3, 1, 1
                occ = int(rng.integers(1, 3))
                sanctioned = 5.0
            elif r < 0.62:
                flat_type = "2 BHK"
                house_sqft = int(rng.integers(780, 1140))
                rooms, beds, baths = 4, 2, 2
                occ = int(rng.integers(2, 5))
                sanctioned = 7.5
            elif r < 0.90:
                flat_type = "3 BHK"
                house_sqft = int(rng.integers(1180, 1620))
                rooms, beds, baths = 5, 3, 3
                occ = int(rng.integers(3, 6))
                sanctioned = 10.0
            else:
                flat_type = "4 BHK"
                house_sqft = int(rng.integers(1680, 2260))
                rooms, beds, baths = 6, 4, 4
                occ = int(rng.integers(4, 7))
                sanctioned = 12.5

            carpet_sqft = int(round(house_sqft * float(rng.uniform(0.70, 0.80))))
            consent = bool(rng.random() < 0.85)
            meter_status = "active" if rng.random() < 0.98 else "intermittent"
            occ_status = "occupied" if rng.random() < 0.96 else "semi_occupied"

            # Realistic appliance portfolio scaled by Flat_Type + House_Area + Occupancy
            owned: list[tuple[str, int]] = [
                ("Refrigerator", 1),
                ("Ceiling Fan", beds + 1),
                ("LED Lighting", rooms + 2),
                ("Wi-Fi Router", 1),
                ("Water Purifier", 1),
                ("Television", 1 if beds <= 2 else 2),
                ("Water Heater", 1 if baths == 1 else 2),
            ]
            if flat_type != "1 BHK" or rng.random() < 0.72:
                owned.append(("Washing Machine", 1))
            if rng.random() < 0.85:
                owned.append(("Laptop", 1 if occ <= 3 else 2))
            if flat_type in ("3 BHK", "4 BHK") and rng.random() < 0.45:
                owned.append(("Desktop Computer", 1))
            if flat_type in ("2 BHK", "3 BHK", "4 BHK"):
                owned.append(("Air Conditioner", 1 if beds == 2 else (2 if beds == 3 else 3)))
            if rng.random() < (0.80 if flat_type != "1 BHK" else 0.45):
                owned.append(("Microwave Oven", 1))
            if rng.random() < 0.50:
                owned.append(("Induction Cooktop", 1))
            if (flat_type in ("3 BHK", "4 BHK") and rng.random() < 0.60) or (
                flat_type == "2 BHK" and rng.random() < 0.25
            ):
                owned.append(("Dishwasher", 1))
            if (flat_type in ("3 BHK", "4 BHK") and rng.random() < 0.40) or (
                flat_type == "2 BHK" and rng.random() < 0.12
            ):
                owned.append(("EV Charger", 1))

            flat_connected_kw = 0.0
            flex_count = 0
            for dev_name, qty in owned:
                sp = _APPLIANCE_SPECS[dev_name]
                rated = round(float(sp["rated"]) * qty, 3)
                typ = round(float(sp["typ"]) * qty, 3)
                energy = round(typ * float(sp["dur"]), 3)
                flat_connected_kw += rated
                if sp["flex"]:
                    flex_count += 1
                app_rows.append(
                    {
                        "Device_ID": f"DEV_{app_counter:05d}",
                        "Flat_ID": flat_id,
                        "Flat_Number": flat_num,
                        "Appliance_Name": dev_name,
                        "Appliance_Category": sp["cat"],
                        "Quantity": qty,
                        "Rated_Power_kW": rated,
                        "Typical_Operating_Power_kW": typ,
                        "Standby_Power_kW": round(float(sp["standby"]) * qty, 4),
                        "Typical_Daily_Operating_Hours": float(sp["dur"]),
                        "Typical_Daily_Energy_kWh": energy,
                        "Is_Flexible": bool(sp["flex"]),
                        "Is_Interruptible": bool(sp["inter"]),
                        "Earliest_Operating_Time": sp["early"],
                        "Latest_Completion_Time": sp["late"],
                        "Preferred_Operating_Time": sp["pref"],
                        "Device_Status": "active",
                        "Device_Priority": int(sp["prio"]),
                        "Optimization_Consent": bool(consent and sp["flex"]),
                        "Is_Synthetic": True,
                    }
                )
                app_counter += 1

            _email_domains = ("gmail.com", "outlook.com", "yahoo.in")
            _phone_prefixes = ("98201", "97654", "96192", "95940", "98198")
            _p_pref = _phone_prefixes[(flat_seq - 1) % len(_phone_prefixes)]
            _p_tail = 41000 + flat_seq * 17
            _e_dom = _email_domains[(flat_seq - 1) % len(_email_domains)]
            flat_rows.append(
                {
                    "Flat_ID": flat_id,
                    "Flat_Number": flat_num,
                    "Building_Name": b.building_name,
                    "Floor_Number": floor,
                    "Flat_Type": flat_type,
                    "House_Area_sqft": house_sqft,
                    "Carpet_Area_sqft": carpet_sqft,
                    "Number_of_Rooms": rooms,
                    "Number_of_Bedrooms": beds,
                    "Number_of_Bathrooms": baths,
                    "Number_of_Occupants": occ,
                    "Resident_Name": f"{fname} {lname}",
                    "Resident_Phone_Number": f"+91 {_p_pref} {_p_tail:05d}",
                    "Resident_Email_ID": f"{fname.lower()}.{lname.lower()}{flat_num}@{_e_dom}",
                    "Occupancy_Status": occ_status,
                    "Meter_ID": meter_id,
                    "Meter_Status": meter_status,
                    "Sanctioned_Load_kW": sanctioned,
                    "Maximum_Allowed_Load_kW": round(sanctioned * 1.1, 2),
                    "Total_Registered_Appliances": len(owned),
                    "Total_Connected_Load_kW": round(flat_connected_kw, 2),
                    "Flexible_Appliance_Count": flex_count,
                    "Optimization_Consent": consent,
                    "Data_Source": b.data_source,
                    "Is_Synthetic": True,
                }
            )

    clean_flats_df = pd.DataFrame(flat_rows)
    clean_apps_df = pd.DataFrame(app_rows)

    # Save clean master baselines cleanly for independent verification
    clean_flats_df.to_parquet(cfg.paths.interim_dir / "clean_flats_truth.parquet", index=False)
    clean_apps_df.to_parquet(cfg.paths.interim_dir / "clean_appliances_truth.parquet", index=False)

    # Inject controlled defects into raw Flat_Master and Appliance_Master
    raw_flats_df = clean_flats_df.copy()
    for idx in rng.choice(len(raw_flats_df), size=5, replace=False):
        raw_flats_df.loc[int(idx), "Resident_Email_ID"] = None
        anomalies.append(
            {"sheet": "Flat_Master", "defect": "missing_optional_email", "row": int(idx)}
        )
    for idx in rng.choice(len(raw_flats_df), size=4, replace=False):
        raw_flats_df.loc[int(idx), "Flat_Number"] = f" {raw_flats_df.loc[int(idx), 'Flat_Number']} "
        anomalies.append(
            {"sheet": "Flat_Master", "defect": "whitespace_in_flat_number", "row": int(idx)}
        )

    raw_apps_df = clean_apps_df.copy()
    name_typos = {
        "Washing Machine": "washing_machine ",
        "Water Heater": " Water Heater",
        "EV Charger": "ev charger",
        "Dishwasher": "Dish-Washer",
    }
    for idx in rng.choice(len(raw_apps_df), size=30, replace=False):
        nm = str(raw_apps_df.loc[int(idx), "Appliance_Name"])
        if nm in name_typos:
            raw_apps_df.loc[int(idx), "Appliance_Name"] = name_typos[nm]
            anomalies.append(
                {
                    "sheet": "Appliance_Master",
                    "defect": "inconsistent_appliance_name",
                    "row": int(idx),
                }
            )

    # 2. Bottom-up appliance sessions & 15-min smart meter power (2024-01-01 to 2026-05-31)
    all_15m = pd.date_range(
        start=f"{b.start_date} 00:00:00",
        end=f"{b.end_date} 23:45:00",
        freq="15min",
    )
    all_days = pd.date_range(start=b.start_date, end=b.end_date, freq="1D")
    n_15m = len(all_15m)
    n_flats = len(clean_flats_df)
    ts_to_pos = {ts: i for i, ts in enumerate(all_15m)}

    flat_ids = clean_flats_df["Flat_ID"].tolist()
    flat_nums = clean_flats_df["Flat_Number"].tolist()
    flat_idx_map = {fid: i for i, fid in enumerate(flat_ids)}
    area_arr = clean_flats_df["House_Area_sqft"].to_numpy(dtype=np.float64)
    occ_arr = clean_flats_df["Number_of_Occupants"].to_numpy(dtype=np.float64)
    sanct_arr = clean_flats_df["Sanctioned_Load_kW"].to_numpy(dtype=np.float64)

    morning_shift = rng.uniform(-0.8, 0.8, n_flats)
    evening_shift = rng.uniform(-0.8, 0.8, n_flats)
    wknd_mult = rng.uniform(0.95, 1.25, n_flats)
    # Non-linear area effect + random household habit multiplier
    habit_scale = (0.35 + 0.35 * (area_arr / 1200.0) ** 0.72 + 0.08 * occ_arr) * rng.uniform(
        0.82, 1.18, n_flats
    )

    flex_apps = clean_apps_df[clean_apps_df["Is_Flexible"]].copy().reset_index(drop=True)
    flex_by_flat: dict[int, list[dict[str, Any]]] = {}
    for row in flex_apps.to_dict(orient="records"):
        flex_by_flat.setdefault(flat_idx_map[row["Flat_ID"]], []).append(row)

    flex_power_15m = np.zeros((n_15m, n_flats), dtype=np.float32)
    op_rows: list[dict[str, Any]] = []
    op_counter = 1

    for day_ts in all_days:
        is_wknd = day_ts.dayofweek >= 5
        day_str = day_ts.strftime("%Y-%m-%d")
        for f_i in range(n_flats):
            for dev in flex_by_flat.get(f_i, []):
                cat = dev["Appliance_Category"]
                if cat == "Water Heater":
                    prob = 0.88 if day_ts.month in (11, 12, 1, 2) else 0.65
                    st_hr = int(np.clip(round(7.0 + morning_shift[f_i] + rng.normal(0, 0.8)), 5, 9))
                elif cat == "Washing Machine":
                    prob = 0.58 if is_wknd else 0.32
                    st_hr = int(
                        np.clip(
                            round(
                                (10.0 if is_wknd else 18.5)
                                + evening_shift[f_i]
                                + rng.normal(0, 0.9)
                            ),
                            7,
                            21,
                        )
                    )
                elif cat == "Dishwasher":
                    prob = 0.55
                    st_hr = int(np.clip(round(21.0 + rng.normal(0, 0.7)), 19, 22))
                else:  # EV Charger
                    prob = 0.50
                    st_hr = int(
                        np.clip(round(19.0 + evening_shift[f_i] + rng.normal(0, 0.7)), 18, 22)
                    )

                if rng.random() > prob:
                    continue

                dur_h = float(dev["Typical_Daily_Operating_Hours"])
                n_slots = max(1, int(round(dur_h * 4)))
                st_ts = day_ts + timedelta(hours=st_hr)
                en_ts = st_ts + timedelta(minutes=15 * n_slots)
                p_kw = float(dev["Typical_Operating_Power_kW"]) * float(rng.uniform(0.95, 1.05))
                e_kwh = round(p_kw * dur_h, 3)

                for s in range(n_slots):
                    pos = ts_to_pos.get(st_ts + timedelta(minutes=15 * s))
                    if pos is not None:
                        flex_power_15m[pos, f_i] += p_kw

                op_rows.append(
                    {
                        "Operation_ID": f"OP_{op_counter:07d}",
                        "Date": day_str,
                        "Flat_ID": flat_ids[f_i],
                        "Flat_Number": flat_nums[f_i],
                        "Device_ID": dev["Device_ID"],
                        "Appliance_Name": dev["Appliance_Name"],
                        "Original_Start_Timestamp": st_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Original_End_Timestamp": en_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Operating_Duration_Hours": dur_h,
                        "Average_Operating_Power_kW": round(p_kw, 3),
                        "Energy_Consumed_kWh": e_kwh,
                        "Is_Flexible": True,
                        "Is_Interruptible": bool(dev["Is_Interruptible"]),
                        "Operating_Status": "completed",
                        "Data_Source": b.data_source,
                        "Is_Synthetic": True,
                    }
                )
                op_counter += 1

    # Background household load (summer AC cooling + occupancy + shared day shock)
    hr_f = (
        all_15m.hour.to_numpy(dtype=np.float64) + all_15m.minute.to_numpy(dtype=np.float64) / 60.0
    )
    doy_f = all_15m.dayofyear.to_numpy(dtype=np.float64)
    is_wknd_f = (all_15m.dayofweek >= 5).astype(np.float64)
    shared_day_shock = np.repeat(rng.normal(1.0, 0.06, len(all_days)), 96)[:n_15m]
    temp_proxy = (
        26.0
        + 7.5 * np.sin(2 * np.pi * (doy_f - 75.0) / 365.25)
        + 5.0 * np.sin(2 * np.pi * (hr_f - 9.0) / 24.0)
    )
    ac_counts = (
        clean_apps_df[clean_apps_df["Appliance_Name"] == "Air Conditioner"]
        .groupby("Flat_ID")["Quantity"]
        .sum()
        .reindex(flat_ids, fill_value=0)
        .to_numpy(dtype=np.float64)
    )

    bg_power_15m = np.zeros((n_15m, n_flats), dtype=np.float32)
    for f_i in range(n_flats):
        morn = np.exp(-0.5 * ((hr_f - (8.0 + morning_shift[f_i])) / 1.5) ** 2)
        eve = np.exp(-0.5 * ((hr_f - (20.2 + evening_shift[f_i])) / 2.2) ** 2)
        base_curve = (
            habit_scale[f_i]
            * (0.42 + 0.48 * morn + 0.88 * eve)
            * np.where(is_wknd_f > 0.5, wknd_mult[f_i], 1.0)
        )
        summer_cool = (
            ac_counts[f_i]
            * 0.65
            * np.maximum(0.0, (temp_proxy - 25.0) / 10.0)
            * (0.35 + 0.65 * np.exp(-0.5 * ((hr_f - 16.5) / 5.0) ** 2))
        )
        noise = rng.normal(1.0, 0.075, n_15m)
        bg_power_15m[:, f_i] = np.clip(
            (base_curve + summer_cool) * shared_day_shock * noise,
            0.12,
            sanct_arr[f_i] * 0.88,
        ).astype(np.float32)

    clean_total_15m = bg_power_15m + flex_power_15m

    # Save clean latent hourly decomposition (background + flex = total) for QA validation
    clean_hourly_truth = (
        pd.DataFrame(
            {
                "timestamp_start": all_15m.floor("1h"),
                "background_kw": bg_power_15m.sum(axis=1),
                "flexible_kw": flex_power_15m.sum(axis=1),
                "total_kw": clean_total_15m.sum(axis=1),
            }
        )
        .groupby("timestamp_start", as_index=False)
        .mean()
    )
    clean_latent_path = cfg.paths.interim_dir / "clean_latent_building_hourly.parquet"
    clean_hourly_truth.to_parquet(clean_latent_path, index=False)

    # 3. Build Wide-Format Raw_Meter_Readings_kW + Inject Realistic Defects
    flat_col_names = [f"Flat_{fn}_kW" for fn in flat_nums]
    raw_mat = np.round(clean_total_15m.astype(np.float64), 3).astype(object)
    ts_strings = all_15m.strftime("%Y-%m-%d %H:%M:%S").tolist()

    # Cell defects inside raw_mat (including visible defects in top 30 rows + full dataset)
    top_rows = list(range(1, min(30, n_15m - 5)))
    for i in range(450):
        rr = int(top_rows[i % len(top_rows)]) if i < 12 else int(rng.integers(5, n_15m - 5))
        cc = int(rng.integers(0, min(12, n_flats))) if i < 12 else int(rng.integers(0, n_flats))
        raw_mat[rr, cc] = None
        anomalies.append(
            {"sheet": "Raw_Meter_Readings_kW", "defect": "missing_value", "r": rr, "c": cc}
        )
    bad_tokens = ("ERR_READ", "N/A", "--", "NULL", "SENSOR_FAIL")
    for i in range(180):
        rr = int(top_rows[(i + 3) % len(top_rows)]) if i < 8 else int(rng.integers(5, n_15m - 5))
        cc = int(rng.integers(0, min(12, n_flats))) if i < 8 else int(rng.integers(0, n_flats))
        raw_mat[rr, cc] = bad_tokens[i % len(bad_tokens)]
        anomalies.append(
            {"sheet": "Raw_Meter_Readings_kW", "defect": "invalid_string", "r": rr, "c": cc}
        )
    for i in range(120):
        rr = int(top_rows[(i + 7) % len(top_rows)]) if i < 5 else int(rng.integers(5, n_15m - 5))
        cc = int(rng.integers(0, min(12, n_flats))) if i < 5 else int(rng.integers(0, n_flats))
        raw_mat[rr, cc] = round(float(-rng.uniform(0.5, 4.2)), 3)
        anomalies.append(
            {"sheet": "Raw_Meter_Readings_kW", "defect": "negative_power", "r": rr, "c": cc}
        )
    for i in range(100):
        rr = int(top_rows[(i + 11) % len(top_rows)]) if i < 4 else int(rng.integers(5, n_15m - 5))
        cc = int(rng.integers(0, min(12, n_flats))) if i < 4 else int(rng.integers(0, n_flats))
        raw_mat[rr, cc] = round(float(rng.uniform(34.0, 49.5)), 3)
        anomalies.append(
            {"sheet": "Raw_Meter_Readings_kW", "defect": "unusual_spike", "r": rr, "c": cc}
        )
    for i in range(120):
        rr = int(top_rows[(i + 15) % len(top_rows)]) if i < 6 else int(rng.integers(5, n_15m - 5))
        cc = int(rng.integers(0, min(12, n_flats))) if i < 6 else int(rng.integers(0, n_flats))
        v = raw_mat[rr, cc]
        if isinstance(v, (int, float)):
            raw_mat[rr, cc] = f"{v:.3f}".replace(".", ",") if i % 2 == 0 else f"  {v:.3f}  "
            anomalies.append(
                {
                    "sheet": "Raw_Meter_Readings_kW",
                    "defect": "decimal_or_whitespace_format",
                    "r": rr,
                    "c": cc,
                }
            )

    # Meter outage streaks (5 flats x 8 intervals = 40 zero-outage cells)
    outage_flats = rng.choice(n_flats, size=5, replace=False)
    for cc in outage_flats:
        r_start = int(rng.integers(100, n_15m - 100))
        for k in range(8):
            raw_mat[r_start + k, int(cc)] = 0.0
        anomalies.append(
            {
                "sheet": "Raw_Meter_Readings_kW",
                "defect": "meter_outage_streak",
                "flat": flat_nums[int(cc)],
                "r_start": r_start,
            }
        )

    # Format inconsistency on 25 timestamps (%Y/%m/%d %H:%M)
    for rr in rng.choice(range(50, n_15m - 50), size=25, replace=False):
        ts_strings[int(rr)] = all_15m[int(rr)].strftime("%Y/%m/%d %H:%M")
        anomalies.append(
            {"sheet": "Raw_Meter_Readings_kW", "defect": "slash_timestamp", "r": int(rr)}
        )

    # Structural row defects: drop 12 rows, duplicate 10 rows (5 conflicting), swap 4 adjacent pairs
    drop_set = {int(x) for x in rng.choice(range(100, n_15m - 100), size=12, replace=False)}
    dup_set = {
        int(x)
        for x in rng.choice(range(100, n_15m - 100), size=10, replace=False)
        if int(x) not in drop_set
    }

    final_ts: list[str] = []
    final_rows: list[list[Any]] = []
    for r_i in range(n_15m):
        if r_i in drop_set:
            anomalies.append(
                {
                    "sheet": "Raw_Meter_Readings_kW",
                    "defect": "missing_timestamp",
                    "ts": ts_strings[r_i],
                }
            )
            continue
        final_ts.append(ts_strings[r_i])
        final_rows.append(raw_mat[r_i].tolist())
        if r_i in dup_set:
            final_ts.append(ts_strings[r_i])
            dup_vals = raw_mat[r_i].tolist()
            if len(anomalies) % 2 == 0 and isinstance(dup_vals[0], (int, float)):
                dup_vals[0] = round(float(dup_vals[0]) * 1.4 + 0.5, 3)
            final_rows.append(dup_vals)
            anomalies.append(
                {"sheet": "Raw_Meter_Readings_kW", "defect": "duplicate_row", "ts": ts_strings[r_i]}
            )

    for sw in (200, 1500, 8000, 25000):
        if sw + 1 < len(final_ts):
            final_ts[sw], final_ts[sw + 1] = final_ts[sw + 1], final_ts[sw]
            final_rows[sw], final_rows[sw + 1] = final_rows[sw + 1], final_rows[sw]
            anomalies.append(
                {"sheet": "Raw_Meter_Readings_kW", "defect": "out_of_order_swap", "row": sw}
            )

    readings_wide_df = pd.DataFrame(final_rows, columns=flat_col_names)
    readings_wide_df.insert(0, "Timestamp", final_ts)

    # Telemetry & Electrical Metadata companion worksheet
    bld_pow_approx = np.round(clean_total_15m.sum(axis=1), 2)
    meta_rows = []
    for r_i in range(n_15m):
        if r_i in drop_set:
            continue
        volt = round(float(230.0 + rng.normal(0.0, 2.2)), 1)
        pf = round(float(np.clip(0.95 + rng.normal(0.0, 0.015), 0.88, 0.99)), 3)
        p_tot = float(bld_pow_approx[r_i])
        cur = round((p_tot * 1000.0) / (volt * pf), 2)
        meta_rows.append(
            {
                "Timestamp": all_15m[r_i].strftime("%Y-%m-%d %H:%M:%S"),
                "Building_Active_Power_kW": p_tot,
                "Building_Interval_Energy_kWh": round(p_tot * 0.25, 3),
                "Voltage_V": volt,
                "Current_A": cur,
                "Power_Factor": pf,
                "Meter_Status": "active",
                "Reading_Status": "simulated_raw",
                "Data_Source": b.data_source,
                "Is_Synthetic": True,
            }
        )
    telemetry_df = pd.DataFrame(meta_rows)

    # 4. Worksheet — Flexible_Device_Requests (including overnight EV charging)
    req_rows: list[dict[str, Any]] = []
    req_counter = 1
    req_dates = [
        "2026-05-15",
        "2026-05-30",
        "2026-05-31",
        "2026-06-01",
        "2026-12-10",
        "2026-12-11",
    ]
    consent_map = clean_flats_df.set_index("Flat_ID")["Optimization_Consent"].to_dict()

    for r_date in req_dates:
        base_dt = pd.Timestamp(f"{r_date} 00:00:00")
        for f_i in range(n_flats):
            fid = flat_ids[f_i]
            consent = bool(consent_map[fid])
            for dev in flex_by_flat.get(f_i, []):
                # Not every flat participates every day (~75% daily request rate)
                if rng.random() > 0.78:
                    continue
                cat = dev["Appliance_Category"]
                dur_h = float(dev["Typical_Daily_Operating_Hours"])
                p_kw = float(dev["Typical_Operating_Power_kW"])
                if cat == "Water Heater":
                    orig_s, early_s, late_e = 7, 4, 10
                elif cat == "Washing Machine":
                    orig_s, early_s, late_e = 18, 6, 23
                elif cat == "Dishwasher":
                    orig_s, early_s, late_e = 20, 12, 24
                else:  # EV Charger crossing midnight
                    orig_s, early_s, late_e = 19, 18, 31

                st_ts = base_dt + timedelta(hours=orig_s)
                en_ts = st_ts + timedelta(hours=dur_h)
                req_rows.append(
                    {
                        "Request_ID": f"REQ_{req_counter:06d}",
                        "Request_Date": r_date,
                        "Flat_ID": fid,
                        "Flat_Number": flat_nums[f_i],
                        "Device_ID": dev["Device_ID"],
                        "Appliance_Name": dev["Appliance_Name"],
                        "Original_Start_Timestamp": st_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Original_End_Timestamp": en_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Required_Operating_Duration_Hours": dur_h,
                        "Required_Energy_kWh": round(p_kw * dur_h, 3),
                        "Earliest_Available_Timestamp": (
                            base_dt + timedelta(hours=early_s)
                        ).strftime("%Y-%m-%d %H:%M:%S"),
                        "Latest_Completion_Timestamp": (base_dt + timedelta(hours=late_e)).strftime(
                            "%Y-%m-%d %H:%M:%S"
                        ),
                        "Is_Interruptible": bool(dev["Is_Interruptible"]),
                        "Resident_Consent": consent,
                        "Device_Priority": int(dev["Device_Priority"]),
                        "Request_Status": "pending_optimization" if consent else "opted_out",
                    }
                )
                req_counter += 1

    requests_df = pd.DataFrame(req_rows)
    ops_df = pd.DataFrame(op_rows)

    # 5. Worksheets — Data_Dictionary & Dataset_Information
    dict_rows = [
        {
            "Worksheet": "Flat_Master",
            "Column": "Flat_ID",
            "Data_Type": "string",
            "Unit": "-",
            "Description": "Unique flat identifier (FLT_101..FLT_2010)",
            "Required": "Required",
            "Allowed_Values": "FLT_101..FLT_2010",
            "Synthetic_Assumptions": "20 floors x 10 flats/floor",
        },
        {
            "Worksheet": "Flat_Master",
            "Column": "House_Area_sqft",
            "Data_Type": "integer",
            "Unit": "sq.ft.",
            "Description": "Total simulated flat floor area",
            "Required": "Required",
            "Allowed_Values": "450-2300",
            "Synthetic_Assumptions": "1BHK:450-750, 2BHK:750-1150, 3BHK:1150-1650, 4BHK:1650-2300",
        },
        {
            "Worksheet": "Flat_Master",
            "Column": "Resident_Phone_Number",
            "Data_Type": "string",
            "Unit": "-",
            "Description": "Fictional non-dialable placeholder",
            "Required": "Required",
            "Allowed_Values": "DEMO-xxxx",
            "Synthetic_Assumptions": "Non-contactable demo placeholder",
        },
        {
            "Worksheet": "Flat_Master",
            "Column": "Resident_Email_ID",
            "Data_Type": "string",
            "Unit": "-",
            "Description": "Dummy resident email on example.com",
            "Required": "Optional",
            "Allowed_Values": "*@example.com",
            "Synthetic_Assumptions": "Reserved dummy domain; never sent real emails",
        },
        {
            "Worksheet": "Appliance_Master",
            "Column": "Rated_Power_kW",
            "Data_Type": "float",
            "Unit": "kW",
            "Description": "Nameplate electrical rating per quantity",
            "Required": "Required",
            "Allowed_Values": ">0",
            "Synthetic_Assumptions": "Standard Indian residential appliance ratings",
        },
        {
            "Worksheet": "Raw_Meter_Readings_kW",
            "Column": "Flat_101_kW..Flat_2010_kW",
            "Data_Type": "float",
            "Unit": "kW",
            "Description": "15-min interval active power per flat (Energy kWh = kW x 0.25)",
            "Required": "Required",
            "Allowed_Values": ">=0 clean (contains injected raw defects)",
            "Synthetic_Assumptions": "Bottom-up appliance + background + AC cooling load",
        },
        {
            "Worksheet": "Meter_Electrical_Metadata",
            "Column": "Voltage_V, Current_A, Power_Factor",
            "Data_Type": "float",
            "Unit": "V, A, PF",
            "Description": "15-min building electrical parameters and interval energy kWh",
            "Required": "Required",
            "Allowed_Values": "V~230, PF 0.85-0.99",
            "Synthetic_Assumptions": "Synthesized balanced residential telemetry",
        },
        {
            "Worksheet": "Appliance_Consumption",
            "Column": "Energy_Consumed_kWh",
            "Data_Type": "float",
            "Unit": "kWh",
            "Description": "Operating session energy = Avg Power x Duration",
            "Required": "Required",
            "Allowed_Values": ">=0",
            "Synthetic_Assumptions": (
                "Sparse flexible appliance session logs reconciling with totals"
            ),
        },
        {
            "Worksheet": "Flexible_Device_Requests",
            "Column": "Earliest_Available_Timestamp..Latest_Completion_Timestamp",
            "Data_Type": "datetime",
            "Unit": "-",
            "Description": "Full ISO window supporting overnight EV charging",
            "Required": "Required",
            "Allowed_Values": "ISO datetime",
            "Synthetic_Assumptions": "Available before MILP optimization starts",
        },
    ]
    data_dict_df = pd.DataFrame(dict_rows)

    info_rows = [
        {"Field": "Dataset_Name", "Value": "GridSmart_Final_Raw_Dataset (GreenView Residency)"},
        {
            "Field": "Building_Name",
            "Value": (
                f"{b.building_name} (1 Building, {b.floors} Floors, "
                f"{b.flats_per_floor} Flats/Floor)"
            ),
        },
        {
            "Field": "Dataset_Date_Range",
            "Value": f"{b.start_date} 00:00:00 to {b.end_date} 23:45:00",
        },
        {"Field": "Total_Flats", "Value": str(len(clean_flats_df))},
        {"Field": "Total_Primary_Meters", "Value": str(len(clean_flats_df))},
        {"Field": "Total_Appliances", "Value": str(len(clean_apps_df))},
        {"Field": "Sampling_Frequency", "Value": f"{b.interval_minutes} minutes"},
        {"Field": "Random_Seed", "Value": str(b.random_seed)},
        {
            "Field": "Synthetic_Status",
            "Value": (
                "Synthetic demonstration dataset — NOT collected from real residents or meters."
            ),
        },
        {
            "Field": "Raw_Meter_Reading_Rows_Wide",
            "Value": (
                f"{len(readings_wide_df):,} timestamps x {n_flats} flats "
                f"(= {len(readings_wide_df) * n_flats:,} flat-intervals)"
            ),
        },
        {"Field": "Appliance_Consumption_Rows", "Value": f"{len(ops_df):,}"},
        {"Field": "Flexible_Device_Requests_Rows", "Value": f"{len(requests_df):,}"},
        {
            "Field": "Methodology",
            "Value": (
                "Bottom-up appliance sessions + non-linear area/occupancy baseline + "
                "weather cooling + controlled raw-data quality defects."
            ),
        },
    ]
    dataset_info_df = pd.DataFrame(info_rows)

    # 6. Write ONE Combined Excel Workbook (constant_memory + tmpdir on D:)
    wb_path = cfg.paths.raw_xlsx
    tmpdir = cfg.paths.interim_dir / "xlsx_tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    wb = xlsxwriter.Workbook(
        str(wb_path),
        {"constant_memory": True, "nan_inf_to_errors": True, "tmpdir": str(tmpdir)},
    )

    worksheets: list[tuple[str, pd.DataFrame]] = [
        ("Flat_Master", raw_flats_df),
        ("Appliance_Master", raw_apps_df),
        ("Raw_Meter_Readings_kW", readings_wide_df),
        ("Meter_Electrical_Metadata", telemetry_df),
        ("Appliance_Consumption", ops_df),
        ("Flexible_Device_Requests", requests_df),
        ("Data_Dictionary", data_dict_df),
        ("Dataset_Information", dataset_info_df),
    ]
    for sname, df_sheet in worksheets:
        print(
            f"Writing worksheet {sname} ({len(df_sheet):,} rows x {df_sheet.shape[1]} cols)...",
            flush=True,
        )
        ws = wb.add_worksheet(sname[:31])
        _write_df_to_ws(ws, df_sheet)
    wb.close()

    # Save private anomaly manifest OUTSIDE data/final_building/raw/ for QA only
    manifest_path = cfg.paths.metadata_dir / "private_anomaly_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "seed": b.random_seed,
                "total_defects": len(anomalies),
                "note": "Private QA manifest — NOT read by cleaning pipeline.",
                "defects": anomalies,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    fsize = int(wb_path.stat().st_size)
    sha = _sha256(wb_path)
    return FinalDatasetBuildResult(
        workbook_path=wb_path,
        file_size_bytes=fsize,
        sha256_checksum=sha,
        worksheet_names=[s for s, _ in worksheets],
        flat_count=len(clean_flats_df),
        appliance_count=len(clean_apps_df),
        meter_row_count=len(readings_wide_df),
        appliance_session_count=len(ops_df),
        request_count=len(requests_df),
        defect_count=len(anomalies),
        anomaly_manifest_path=manifest_path,
        clean_latent_path=clean_latent_path,
    )
