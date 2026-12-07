"""Master data generators (Datasets A-F, J, K) for GreenView Residency."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from gridsmart.society.config import DemoSocietySettings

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

# Engineering assumptions for residential household appliances
_APPLIANCE_SPECS: dict[str, dict[str, Any]] = {
    "Refrigerator": {
        "category": "Refrigerator",
        "rated_kw": 0.22,
        "typ_kw": 0.14,
        "standby_kw": 0.02,
        "dur_h": 24.0,
        "flex": False,
        "inter": False,
        "early": "00:00",
        "late": "24:00",
        "pref": "00:00",
        "prio": 1,
    },
    "Ceiling Fan": {
        "category": "Fan",
        "rated_kw": 0.075,
        "typ_kw": 0.065,
        "standby_kw": 0.0,
        "dur_h": 12.0,
        "flex": False,
        "inter": False,
        "early": "00:00",
        "late": "24:00",
        "pref": "08:00",
        "prio": 1,
    },
    "LED Lighting": {
        "category": "Lighting",
        "rated_kw": 0.06,
        "typ_kw": 0.05,
        "standby_kw": 0.0,
        "dur_h": 7.0,
        "flex": False,
        "inter": False,
        "early": "06:00",
        "late": "23:00",
        "pref": "18:00",
        "prio": 1,
    },
    "Wi-Fi Router": {
        "category": "Networking",
        "rated_kw": 0.015,
        "typ_kw": 0.012,
        "standby_kw": 0.01,
        "dur_h": 24.0,
        "flex": False,
        "inter": False,
        "early": "00:00",
        "late": "24:00",
        "pref": "00:00",
        "prio": 1,
    },
    "Television": {
        "category": "Entertainment",
        "rated_kw": 0.14,
        "typ_kw": 0.11,
        "standby_kw": 0.005,
        "dur_h": 4.0,
        "flex": False,
        "inter": False,
        "early": "07:00",
        "late": "23:00",
        "pref": "19:00",
        "prio": 2,
    },
    "Computer": {
        "category": "Computing",
        "rated_kw": 0.18,
        "typ_kw": 0.12,
        "standby_kw": 0.01,
        "dur_h": 6.0,
        "flex": False,
        "inter": False,
        "early": "08:00",
        "late": "22:00",
        "pref": "10:00",
        "prio": 2,
    },
    "Water Purifier": {
        "category": "Kitchen",
        "rated_kw": 0.06,
        "typ_kw": 0.05,
        "standby_kw": 0.004,
        "dur_h": 2.0,
        "flex": False,
        "inter": False,
        "early": "06:00",
        "late": "22:00",
        "pref": "07:00",
        "prio": 1,
    },
    "Air Conditioner": {
        "category": "HVAC",
        "rated_kw": 1.50,
        "typ_kw": 1.25,
        "standby_kw": 0.01,
        "dur_h": 4.0,
        "flex": False,
        "inter": False,
        "early": "12:00",
        "late": "24:00",
        "pref": "21:00",
        "prio": 2,
    },
    "Microwave Oven": {
        "category": "Kitchen",
        "rated_kw": 1.20,
        "typ_kw": 1.10,
        "standby_kw": 0.003,
        "dur_h": 0.5,
        "flex": False,
        "inter": False,
        "early": "07:00",
        "late": "22:00",
        "pref": "19:00",
        "prio": 2,
    },
    "Induction Cooktop": {
        "category": "Kitchen",
        "rated_kw": 1.80,
        "typ_kw": 1.40,
        "standby_kw": 0.002,
        "dur_h": 1.0,
        "flex": False,
        "inter": False,
        "early": "07:00",
        "late": "22:00",
        "pref": "19:00",
        "prio": 1,
    },
    "Washing Machine": {
        "category": "Washing Machine",
        "rated_kw": 1.80,
        "typ_kw": 1.50,
        "standby_kw": 0.005,
        "dur_h": 2.0,
        "flex": True,
        "inter": False,
        "early": "06:00",
        "late": "23:00",
        "pref": "18:00",
        "prio": 3,
    },
    "Geyser": {
        "category": "Geyser",
        "rated_kw": 2.00,
        "typ_kw": 1.80,
        "standby_kw": 0.0,
        "dur_h": 1.0,
        "flex": True,
        "inter": False,
        "early": "04:00",
        "late": "10:00",
        "pref": "07:00",
        "prio": 2,
    },
    "Dishwasher": {
        "category": "Dishwasher",
        "rated_kw": 1.50,
        "typ_kw": 1.30,
        "standby_kw": 0.004,
        "dur_h": 2.0,
        "flex": True,
        "inter": False,
        "early": "12:00",
        "late": "24:00",
        "pref": "21:00",
        "prio": 3,
    },
    "EV Charger": {
        "category": "EV Charger",
        "rated_kw": 3.30,
        "typ_kw": 3.20,
        "standby_kw": 0.01,
        "dur_h": 3.0,
        "flex": True,
        "inter": True,
        "early": "18:00",
        "late": "07:00",
        "pref": "19:00",
        "prio": 3,
    },
}


@dataclass
class MasterDataBundle:
    society_df: pd.DataFrame
    buildings_df: pd.DataFrame
    flats_df: pd.DataFrame
    residents_df: pd.DataFrame
    meters_df: pd.DataFrame
    appliances_df: pd.DataFrame
    tariffs_df: pd.DataFrame
    weather_df: pd.DataFrame
    occupancy_df: pd.DataFrame
    clean_appliances_df: pd.DataFrame
    clean_residents_df: pd.DataFrame
    defect_records: list[dict[str, Any]]


def generate_master_datasets(cfg: DemoSocietySettings) -> MasterDataBundle:
    """Generate clean + realistically flawed raw master datasets (Datasets A-F, J, K)."""
    rng = np.random.default_rng(cfg.society.random_seed)
    soc = cfg.society
    n_buildings = len(soc.buildings)
    flats_per_building = soc.floors_per_building * soc.flats_per_floor
    total_flats = n_buildings * flats_per_building
    defect_records: list[dict[str, Any]] = []

    # Dataset A — Society Master
    society_df = pd.DataFrame(
        [
            {
                "Society_ID": soc.society_id,
                "Society_Name": soc.society_name,
                "Society_Type": soc.society_type,
                "Number_of_Buildings": n_buildings,
                "Number_of_Flats": total_flats,
                "Timezone": soc.timezone,
                "Configured_Grid_Capacity_kW": soc.configured_grid_capacity_kw,
                "Data_Source": soc.data_source,
                "Is_Synthetic": True,
            }
        ]
    )

    # Dataset B — Building Master
    buildings_rows: list[dict[str, Any]] = []
    meter_rows: list[dict[str, Any]] = []
    for b_letter in soc.buildings:
        b_id = f"BLD_{b_letter}"
        cmn_meter_id = f"CMN_MTR_{b_letter}"
        buildings_rows.append(
            {
                "Building_ID": b_id,
                "Society_ID": soc.society_id,
                "Building_Name": f"Building {b_letter}",
                "Number_of_Floors": soc.floors_per_building,
                "Number_of_Flats": flats_per_building,
                "Building_Type": "Residential Tower",
                "Common_Area_Meter_ID": cmn_meter_id,
                "Configured_Capacity_kW": soc.building_capacity_kw,
            }
        )
        meter_rows.append(
            {
                "Meter_ID": cmn_meter_id,
                "Flat_ID": None,
                "Flat_Number": f"{b_letter}-COMMON",
                "Meter_Type": "common_area_meter",
                "Installation_Date": "2023-12-15",
                "Meter_Status": "active",
                "Reading_Interval_Minutes": soc.interval_minutes,
                "Measurement_Unit": "kW",
                "Configured_Maximum_Load_kW": soc.building_capacity_kw,
                "Data_Source": soc.data_source,
                "Is_Synthetic": True,
            }
        )
    buildings_df = pd.DataFrame(buildings_rows)

    # Datasets C, D, E, F — Flats (200), Residents (200), Meters (200+4), Appliances
    flats_rows: list[dict[str, Any]] = []
    res_rows: list[dict[str, Any]] = []
    app_rows: list[dict[str, Any]] = []
    flat_idx = 0
    app_counter = 1

    for b_letter in soc.buildings:
        b_id = f"BLD_{b_letter}"
        for floor in range(1, soc.floors_per_building + 1):
            for unit in range(1, soc.flats_per_floor + 1):
                flat_idx += 1
                flat_num = f"{b_letter}-{floor}{unit:02d}"
                flat_id = f"FLT_{b_letter}{floor}{unit:02d}"
                meter_id = f"MTR_{b_letter}{floor}{unit:02d}"
                res_id = f"RES_{flat_idx:04d}"

                # Realistic flat type mix: 25% 1 BHK, 45% 2 BHK, 30% 3 BHK
                r_type = rng.random()
                if r_type < 0.25:
                    flat_type = "1 BHK"
                    area_sqft = int(rng.integers(580, 740))
                    occupants = int(rng.integers(1, 3))
                    sanctioned_kw = 5.0
                elif r_type < 0.70:
                    flat_type = "2 BHK"
                    area_sqft = int(rng.integers(920, 1180))
                    occupants = int(rng.integers(2, 5))
                    sanctioned_kw = 7.5
                else:
                    flat_type = "3 BHK"
                    area_sqft = int(rng.integers(1320, 1720))
                    occupants = int(rng.integers(3, 6))
                    sanctioned_kw = 10.0

                max_allowed_kw = round(sanctioned_kw * 1.1, 2)
                occ_status = "occupied" if rng.random() < 0.96 else "semi_occupied"
                opt_consent = bool(rng.random() < 0.85)
                meter_status = "active" if rng.random() < 0.985 else "intermittent"

                flats_rows.append(
                    {
                        "Flat_ID": flat_id,
                        "Society_ID": soc.society_id,
                        "Building_ID": b_id,
                        "Building_Name": f"Building {b_letter}",
                        "Floor_Number": floor,
                        "Flat_Number": flat_num,
                        "Flat_Type": flat_type,
                        "Floor_Area_sqft": area_sqft,
                        "Number_of_Occupants": occupants,
                        "Occupancy_Status": occ_status,
                        "Meter_ID": meter_id,
                        "Sanctioned_Load_kW": sanctioned_kw,
                        "Maximum_Allowed_Load_kW": max_allowed_kw,
                        "Flexible_Load_Participation": opt_consent,
                        "Data_Source": soc.data_source,
                        "Is_Synthetic": True,
                    }
                )

                fname = _FIRST_NAMES[(flat_idx * 7 + floor) % len(_FIRST_NAMES)]
                lname = _LAST_NAMES[(flat_idx * 3 + unit) % len(_LAST_NAMES)]
                contact_method = str(rng.choice(["app_notification", "email", "sms_disabled_demo"]))
                res_rows.append(
                    {
                        "Resident_ID": res_id,
                        "Flat_ID": flat_id,
                        "Flat_Number": flat_num,
                        "Resident_Name": f"{fname} {lname}",
                        "Phone_Number": f"DEMO-{flat_idx:04d}",
                        "Email_ID": f"resident.{flat_num.lower()}@example.com",
                        "Number_of_Family_Members": occupants,
                        "Preferred_Contact_Method": contact_method,
                        "Optimization_Consent": opt_consent,
                        "Notification_Preference": "peak_advisory" if opt_consent else "none",
                        "Data_Source": soc.data_source,
                        "Is_Synthetic": True,
                    }
                )

                meter_rows.append(
                    {
                        "Meter_ID": meter_id,
                        "Flat_ID": flat_id,
                        "Flat_Number": flat_num,
                        "Meter_Type": "residential_smart_meter",
                        "Installation_Date": "2023-12-15",
                        "Meter_Status": meter_status,
                        "Reading_Interval_Minutes": soc.interval_minutes,
                        "Measurement_Unit": "kW",
                        "Configured_Maximum_Load_kW": max_allowed_kw,
                        "Data_Source": soc.data_source,
                        "Is_Synthetic": True,
                    }
                )

                # Appliance ownership based on Flat_Type + occupancy
                owned: list[tuple[str, int]] = [
                    ("Refrigerator", 1),
                    (
                        "Ceiling Fan",
                        2 if flat_type == "1 BHK" else (3 if flat_type == "2 BHK" else 4),
                    ),
                    (
                        "LED Lighting",
                        4 if flat_type == "1 BHK" else (6 if flat_type == "2 BHK" else 8),
                    ),
                    ("Wi-Fi Router", 1),
                    ("Water Purifier", 1),
                    ("Television", 1),
                    ("Geyser", 1 if flat_type != "3 BHK" else 2),
                ]
                if flat_type in ("2 BHK", "3 BHK") or rng.random() < 0.70:
                    owned.append(("Washing Machine", 1))
                if flat_type in ("2 BHK", "3 BHK") or rng.random() < 0.55:
                    owned.append(("Computer", 1 if flat_type != "3 BHK" else 2))
                if flat_type == "3 BHK" or (flat_type == "2 BHK" and rng.random() < 0.80):
                    owned.append(("Air Conditioner", 1 if flat_type == "2 BHK" else 2))
                if rng.random() < (0.75 if flat_type != "1 BHK" else 0.45):
                    owned.append(("Microwave Oven", 1))
                if rng.random() < 0.45:
                    owned.append(("Induction Cooktop", 1))
                if (flat_type == "3 BHK" and rng.random() < 0.55) or (
                    flat_type == "2 BHK" and rng.random() < 0.25
                ):
                    owned.append(("Dishwasher", 1))
                if (flat_type == "3 BHK" and rng.random() < 0.35) or (
                    flat_type == "2 BHK" and rng.random() < 0.14
                ):
                    owned.append(("EV Charger", 1))

                for dev_name, qty in owned:
                    spec = _APPLIANCE_SPECS[dev_name]
                    rated_kw = round(float(spec["rated_kw"] * qty), 3)
                    typ_kw = round(float(spec["typ_kw"] * qty), 3)
                    req_kwh = round(typ_kw * float(spec["dur_h"]), 3)
                    app_rows.append(
                        {
                            "Device_ID": f"DEV_{app_counter:05d}",
                            "Flat_ID": flat_id,
                            "Flat_Number": flat_num,
                            "Device_Name": dev_name,
                            "Device_Category": spec["category"],
                            "Device_Quantity": qty,
                            "Rated_Power_kW": rated_kw,
                            "Typical_Operating_Power_kW": typ_kw,
                            "Standby_Power_kW": round(float(spec["standby_kw"] * qty), 4),
                            "Typical_Operating_Duration_Hours": spec["dur_h"],
                            "Required_Energy_kWh": req_kwh,
                            "Is_Flexible": bool(spec["flex"]),
                            "Is_Interruptible": bool(spec["inter"]),
                            "Earliest_Operating_Time": spec["early"],
                            "Latest_Completion_Time": spec["late"],
                            "Preferred_Operating_Time": spec["pref"],
                            "Priority": int(spec["prio"]),
                            "Optimization_Consent": bool(opt_consent and spec["flex"]),
                            "Device_Status": "active",
                            "Data_Source": soc.data_source,
                            "Is_Synthetic": True,
                        }
                    )
                    app_counter += 1

    flats_df = pd.DataFrame(flats_rows)
    clean_residents_df = pd.DataFrame(res_rows)
    meters_df = pd.DataFrame(meter_rows)
    clean_appliances_df = pd.DataFrame(app_rows)

    # Inject realistic raw defects into residents & appliances (preserving clean latent copies)
    residents_raw_df = clean_residents_df.copy()
    for idx in rng.choice(len(residents_raw_df), size=6, replace=False):
        residents_raw_df.loc[int(idx), "Email_ID"] = None
        defect_records.append(
            {
                "dataset": "raw_residents.xlsx",
                "defect_type": "missing_optional_email",
                "row_index": int(idx),
                "resident_id": residents_raw_df.loc[int(idx), "Resident_ID"],
            }
        )
    for idx in rng.choice(len(residents_raw_df), size=4, replace=False):
        residents_raw_df.loc[int(idx), "Flat_Number"] = (
            f" {residents_raw_df.loc[int(idx), 'Flat_Number']} "
        )
        defect_records.append(
            {
                "dataset": "raw_residents.xlsx",
                "defect_type": "whitespace_in_identifier",
                "row_index": int(idx),
            }
        )

    appliances_raw_df = clean_appliances_df.copy()
    spelling_variants = {
        "Washing Machine": "washing_machine ",
        "Geyser": " Geyser",
        "EV Charger": "ev charger",
        "Dishwasher": "Dish-Washer",
    }
    for idx in rng.choice(len(appliances_raw_df), size=25, replace=False):
        cat = str(appliances_raw_df.loc[int(idx), "Device_Category"])
        if cat in spelling_variants:
            appliances_raw_df.loc[int(idx), "Device_Category"] = spelling_variants[cat]
            defect_records.append(
                {
                    "dataset": "raw_appliances.xlsx",
                    "defect_type": "inconsistent_category_spelling",
                    "row_index": int(idx),
                    "device_id": appliances_raw_df.loc[int(idx), "Device_ID"],
                }
            )

    # Dataset J — Electricity Tariffs (ToU)
    tariff_rows: list[dict[str, Any]] = []
    t_idx = 1
    for band_key, band in cfg.tariffs_inr_per_kwh.items():
        hrs = sorted(band.hours)
        tariff_rows.append(
            {
                "Tariff_ID": f"TRF_{t_idx:02d}_{band_key.upper()}",
                "Tariff_Name": f"Simulated ToU - {band.label}",
                "Applicable_Date": "2024-01-01 to 2026-06-30",
                "Start_Time": f"{hrs[0]:02d}:00",
                "End_Time": f"{(hrs[-1] + 1):02d}:00",
                "Rate_INR_per_kWh": band.rate,
                "Tariff_Period": band.label,
                "Day_Type": "All Days",
                "Is_Simulated": True,
            }
        )
        t_idx += 1
    tariffs_df = pd.DataFrame(tariff_rows)

    # Dataset K — Simulated Hourly Weather & Society Occupancy (available at forecast time)
    hourly_ts = pd.date_range(
        start=f"{soc.start_date} 00:00:00",
        end=f"{soc.end_date} 23:00:00",
        freq="1h",
    )
    doy = hourly_ts.dayofyear.to_numpy(dtype=np.float64)
    hr = hourly_ts.hour.to_numpy(dtype=np.float64)
    is_wknd = (hourly_ts.dayofweek >= 5).astype(np.float64)
    # Pune/Western-India-like residential seasonal temperature curve
    seasonal_temp = 26.0 + 7.5 * np.sin(2 * np.pi * (doy - 75.0) / 365.25)
    diurnal_temp = 5.5 * np.sin(2 * np.pi * (hr - 9.0) / 24.0)
    temp_c = np.round(seasonal_temp + diurnal_temp + rng.normal(0.0, 0.9, len(hourly_ts)), 2)
    humidity = np.clip(
        np.round(58.0 + 18.0 * np.sin(2 * np.pi * (doy - 170.0) / 365.25) - diurnal_temp * 1.4, 1),
        22.0,
        95.0,
    )
    occ_ratio = np.clip(
        np.round(
            0.88
            - 0.34 * np.exp(-0.5 * ((hr - 13.5) / 3.2) ** 2) * (1.0 - 0.65 * is_wknd)
            + rng.normal(0.0, 0.02, len(hourly_ts)),
            3,
        ),
        0.35,
        0.99,
    )
    weather_df = pd.DataFrame(
        {
            "Timestamp": hourly_ts.strftime("%Y-%m-%d %H:%M:%S"),
            "Temperature_C": temp_c,
            "Humidity_Pct": humidity,
            "Is_Simulated": True,
        }
    )
    occupancy_df = pd.DataFrame(
        {
            "Timestamp": hourly_ts.strftime("%Y-%m-%d %H:%M:%S"),
            "Society_ID": soc.society_id,
            "Estimated_Home_Occupancy_Ratio": occ_ratio,
            "Is_Weekend": is_wknd.astype(bool),
            "Is_Simulated": True,
        }
    )

    return MasterDataBundle(
        society_df=society_df,
        buildings_df=buildings_df,
        flats_df=flats_df,
        residents_df=residents_raw_df,
        meters_df=meters_df,
        appliances_df=appliances_raw_df,
        tariffs_df=tariffs_df,
        weather_df=weather_df,
        occupancy_df=occupancy_df,
        clean_appliances_df=clean_appliances_df,
        clean_residents_df=clean_residents_df,
        defect_records=defect_records,
    )


def export_master_workbooks(bundle: MasterDataBundle, cfg: DemoSocietySettings) -> list[Path]:
    """Write Datasets A-F, J, K to raw Excel workbooks."""
    m_dir = cfg.paths.master_data_dir
    t_dir = cfg.paths.tariffs_dir
    m_dir.mkdir(parents=True, exist_ok=True)
    t_dir.mkdir(parents=True, exist_ok=True)

    outputs: list[tuple[Path, str, pd.DataFrame]] = [
        (m_dir / "raw_society.xlsx", "SocietyMaster", bundle.society_df),
        (m_dir / "raw_buildings.xlsx", "BuildingMaster", bundle.buildings_df),
        (m_dir / "raw_flats.xlsx", "FlatMaster", bundle.flats_df),
        (m_dir / "raw_residents.xlsx", "ResidentMaster", bundle.residents_df),
        (m_dir / "raw_smart_meters.xlsx", "SmartMeterMaster", bundle.meters_df),
        (m_dir / "raw_appliances.xlsx", "ApplianceMaster", bundle.appliances_df),
        (t_dir / "raw_electricity_tariffs.xlsx", "ElectricityTariffs", bundle.tariffs_df),
        (m_dir / "raw_weather.xlsx", "WeatherData", bundle.weather_df),
        (m_dir / "raw_occupancy.xlsx", "OccupancyData", bundle.occupancy_df),
    ]
    written: list[Path] = []
    for path, sheet, df in outputs:
        df.to_excel(path, index=False, sheet_name=sheet)
        written.append(path)
    return written
