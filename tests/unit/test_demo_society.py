"""Automated verification tests for GreenView Residency 200-flat simulation."""

from __future__ import annotations

import itertools
from pathlib import Path

import pandas as pd
import pytest
from backend.app import create_app
from fastapi.testclient import TestClient

from gridsmart.society.config import load_demo_society_settings
from gridsmart.society.master_generator import generate_master_datasets
from gridsmart.society.milp_society import run_society_milp_optimization


@pytest.mark.unit
def test_society_master_topology_and_privacy() -> None:
    cfg = load_demo_society_settings(Path("configs/demo_society.yaml"))
    bundle = generate_master_datasets(cfg)

    assert len(bundle.buildings_df) == 4
    assert len(bundle.flats_df) == 200
    assert bundle.flats_df["Flat_ID"].nunique() == 200
    assert bundle.flats_df["Flat_Number"].nunique() == 200
    assert (bundle.flats_df.groupby("Building_ID").size() == 50).all()

    # 200 residential meters + 4 clearly distinguished common-area meters
    res_meters = bundle.meters_df[bundle.meters_df["Meter_Type"] == "residential_smart_meter"]
    cmn_meters = bundle.meters_df[bundle.meters_df["Meter_Type"] == "common_area_meter"]
    assert len(res_meters) == 200
    assert len(cmn_meters) == 4

    # Foreign-key integrity & non-contactable fictional resident details
    valid_flats = set(bundle.flats_df["Flat_ID"])
    assert set(bundle.clean_residents_df["Flat_ID"]).issubset(valid_flats)
    assert set(bundle.clean_appliances_df["Flat_ID"]).issubset(valid_flats)
    assert bundle.clean_residents_df["Phone_Number"].str.startswith("DEMO-").all()
    assert bundle.clean_residents_df["Email_ID"].str.endswith("@example.com").all()


@pytest.mark.unit
def test_society_milp_exhaustive_optimality_consent_and_overnight() -> None:
    """Verify MILP matches brute-force global optimum, consent, and overnight EV."""
    flats_df = pd.DataFrame(
        [
            {
                "Flat_ID": "FLT_A101",
                "Building_ID": "BLD_A",
                "Building_Name": "Building A",
                "Flexible_Load_Participation": True,
                "Maximum_Allowed_Load_kW": 10.0,
            },
            {
                "Flat_ID": "FLT_A102",
                "Building_ID": "BLD_A",
                "Building_Name": "Building A",
                "Flexible_Load_Participation": False,
                "Maximum_Allowed_Load_kW": 10.0,
            },
        ]
    )
    residents_df = pd.DataFrame(
        [
            {"Flat_ID": "FLT_A101", "Resident_Name": "Demo One"},
            {"Flat_ID": "FLT_A102", "Resident_Name": "Demo Two"},
        ]
    )
    appliances_df = pd.DataFrame(
        [
            {"Device_ID": "DEV_1", "Device_Category": "Washing Machine"},
            {"Device_ID": "DEV_2", "Device_Category": "EV Charger"},
            {"Device_ID": "DEV_3", "Device_Category": "Geyser"},
        ]
    )
    # Two opted-in devices in A101 (non-interruptible + overnight EV) + opted-out in A102
    requests_df = pd.DataFrame(
        [
            {
                "Request_ID": "REQ_1",
                "Request_Date": "2026-05-15",
                "Flat_ID": "FLT_A101",
                "Flat_Number": "A-101",
                "Resident_ID": "RES_1",
                "Device_ID": "DEV_1",
                "Device_Name": "Washing Machine",
                "Original_Start_Timestamp": "2026-05-15 18:00:00",
                "Required_Operating_Duration_Hours": 2.0,
                "Required_Energy_kWh": 3.0,
                "Earliest_Available_Timestamp": "2026-05-15 16:00:00",
                "Latest_Completion_Timestamp": "2026-05-15 22:00:00",
                "Is_Interruptible": False,
                "Priority": 2,
                "Resident_Consent": True,
                "Request_Status": "pending",
            },
            {
                "Request_ID": "REQ_2",
                "Request_Date": "2026-05-15",
                "Flat_ID": "FLT_A101",
                "Flat_Number": "A-101",
                "Resident_ID": "RES_1",
                "Device_ID": "DEV_2",
                "Device_Name": "EV Charger",
                "Original_Start_Timestamp": "2026-05-15 19:00:00",
                "Required_Operating_Duration_Hours": 2.0,
                "Required_Energy_kWh": 6.0,
                "Earliest_Available_Timestamp": "2026-05-15 18:00:00",
                "Latest_Completion_Timestamp": "2026-05-16 06:00:00",
                "Is_Interruptible": True,
                "Priority": 3,
                "Resident_Consent": True,
                "Request_Status": "pending",
            },
            {
                "Request_ID": "REQ_3",
                "Request_Date": "2026-05-15",
                "Flat_ID": "FLT_A102",
                "Flat_Number": "A-102",
                "Resident_ID": "RES_2",
                "Device_ID": "DEV_3",
                "Device_Name": "Geyser",
                "Original_Start_Timestamp": "2026-05-15 19:00:00",
                "Required_Operating_Duration_Hours": 1.0,
                "Required_Energy_kWh": 2.0,
                "Earliest_Available_Timestamp": "2026-05-15 05:00:00",
                "Latest_Completion_Timestamp": "2026-05-15 21:00:00",
                "Is_Interruptible": False,
                "Priority": 2,
                "Resident_Consent": False,
                "Request_Status": "opted_out",
            },
        ]
    )
    bg = [10.0] * 24
    bg[18] = 25.0
    bg[19] = 28.0
    bg[20] = 25.0
    tariff = {h: (4.0 if h < 6 else (12.0 if 18 <= h <= 21 else 7.0)) for h in range(24)}

    out = run_society_milp_optimization(
        forecast_date="2026-05-15",
        hourly_total_demand_kw=bg,
        requests_df=requests_df,
        flats_df=flats_df,
        residents_df=residents_df,
        appliances_df=appliances_df,
        tariff_map=tariff,
        mode="peak",
    )
    assert out.status == "optimal"
    assert out.is_valid is True
    assert abs(out.total_energy_before_kwh - out.total_energy_after_kwh) < 1e-4

    recs = {r["request_id"]: r for r in out.device_recommendations}
    # Opted-out flat A-102 MUST NOT move
    assert recs["REQ_3"]["was_shifted"] is False
    assert recs["REQ_3"]["recommended_slots"] == [19]
    # Overnight EV charger can use slots >= 24 (after midnight)
    assert all(18 <= s < 30 for s in recs["REQ_2"]["recommended_slots"])

    # Brute-force check on REQ_1 starts (16..20) and REQ_2 2-slot subsets
    best_bf_peak = float("inf")
    base_bg = [out.fixed_background_kw[h] + (2.0 if h == 19 else 0.0) for h in range(24)]
    for s1 in range(16, 21):
        for ev_slots in itertools.combinations(range(18, 30), 2):
            load = list(base_bg)
            for h in (s1, s1 + 1):
                load[h] += 1.5
            for h in ev_slots:
                if h < 24:
                    load[h] += 3.0
            best_bf_peak = min(best_bf_peak, max(load))
    assert abs(out.optimized_peak_kw - best_bf_peak) < 1e-2

    # Infeasible capacity limit check
    infeas = run_society_milp_optimization(
        forecast_date="2026-05-15",
        hourly_total_demand_kw=bg,
        requests_df=requests_df,
        flats_df=flats_df,
        residents_df=residents_df,
        appliances_df=appliances_df,
        tariff_map=tariff,
        mode="peak",
        grid_capacity_kw=5.0,
    )
    assert infeas.status == "infeasible"
    assert infeas.is_valid is False


@pytest.mark.unit
def test_society_processed_artifacts_and_api_if_built() -> None:
    cfg = load_demo_society_settings(Path("configs/demo_society.yaml"))
    if not (cfg.paths.processed_dir / "hourly_society_consumption.parquet").exists():
        pytest.skip("Demo society processed pipeline not yet built")

    app = create_app(load_default_forecasting_engine=False)
    with TestClient(app) as client:
        r_ov = client.get("/api/v1/society/overview")
        assert r_ov.status_code == 200
        assert r_ov.json()["total_flats"] == 200
        assert len(r_ov.json()["buildings"]) == 4

        r_fl = client.get("/api/v1/society/flats?building=BLD_A")
        assert r_fl.status_code == 200
        assert r_fl.json()["total"] == 50

        r_prof = client.get("/api/v1/society/flats/A-101")
        assert r_prof.status_code == 200
        assert r_prof.json()["resident"]["phone_number"].startswith("DEMO-")

        r_fc = client.post(
            "/api/v1/society/forecasts",
            json={"scope": "society", "forecast_date": "2026-05-15"},
        )
        assert r_fc.status_code == 200
        assert len(r_fc.json()["predictions"]) == 24

        r_opt = client.post(
            "/api/v1/society/optimize",
            json={"forecast_date": "2026-05-15", "mode": "balanced"},
        )
        assert r_opt.status_code == 200
        assert r_opt.json()["is_valid"] is True
        assert r_opt.json()["rescheduled_devices"] > 0

        r_dl = client.get("/api/v1/society/reports/model_comparison/download?fmt=xlsx")
        assert r_dl.status_code == 200
        assert len(r_dl.content) > 500
