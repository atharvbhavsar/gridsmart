"""Comprehensive automated tests for GridSmart Final 200-Flat Single-Building PRD."""

from __future__ import annotations

import itertools
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from backend.app import create_app
from fastapi.testclient import TestClient

from gridsmart.final_building.config import load_final_building_settings
from gridsmart.final_building.email_service import (
    compose_flat_owner_email,
    compose_recommendation_email,
    send_notifications_to_all,
    send_recommendation_email,
)
from gridsmart.final_building.milp_optimizer import run_final_building_milp


@pytest.mark.unit
def test_final_single_raw_excel_workbook_structure() -> None:
    cfg = load_final_building_settings(Path("configs/final_building.yaml"))
    wb_path = cfg.paths.raw_xlsx
    if not wb_path.exists():
        pytest.skip("Final combined Excel workbook not yet generated")

    # Strictly ONE primary raw Excel file in data/final_building/raw/
    raw_files = list(wb_path.parent.glob("*.xlsx"))
    assert [f.name for f in raw_files] == ["GridSmart_Final_Raw_Dataset.xlsx"]

    flats = pd.read_excel(wb_path, sheet_name="Flat_Master", engine="calamine")
    apps = pd.read_excel(wb_path, sheet_name="Appliance_Master", engine="calamine")
    info = pd.read_excel(wb_path, sheet_name="Dataset_Information", engine="calamine")
    assert len(flats) == 200
    assert flats["Flat_ID"].nunique() == 200
    assert flats["Floor_Number"].nunique() == 20
    assert (flats.groupby("Floor_Number").size() == 10).all()
    assert (flats["Building_Name"] == "GreenView Residency").all()
    assert (flats["Carpet_Area_sqft"] <= flats["House_Area_sqft"]).all()
    assert flats["Meter_ID"].nunique() == 200
    assert set(apps["Flat_ID"]).issubset(set(flats["Flat_ID"]))
    assert not info.empty


@pytest.mark.unit
def test_final_milp_exhaustive_peak_minimization_and_overnight() -> None:
    flats_df = pd.DataFrame(
        [
            {
                "Flat_ID": "FLT_305",
                "Flat_Number": "305",
                "Floor_Number": 3,
                "Resident_Name": "Demo A",
                "Optimization_Consent": True,
                "Maximum_Allowed_Load_kW": 10.0,
            },
            {
                "Flat_ID": "FLT_306",
                "Flat_Number": "306",
                "Floor_Number": 3,
                "Resident_Name": "Demo B",
                "Optimization_Consent": False,
                "Maximum_Allowed_Load_kW": 10.0,
            },
        ]
    )
    apps_df = pd.DataFrame(
        [
            {"Device_ID": "DEV_1", "Appliance_Category": "Washing Machine", "Is_Flexible": True},
            {"Device_ID": "DEV_2", "Appliance_Category": "EV Charger", "Is_Flexible": True},
            {"Device_ID": "DEV_3", "Appliance_Category": "Water Heater", "Is_Flexible": True},
        ]
    )
    reqs_df = pd.DataFrame(
        [
            {
                "Request_ID": "REQ_1",
                "Request_Date": "2026-05-15",
                "Flat_ID": "FLT_305",
                "Flat_Number": "305",
                "Device_ID": "DEV_1",
                "Appliance_Name": "Washing Machine",
                "Original_Start_Timestamp": "2026-05-15 18:00:00",
                "Original_End_Timestamp": "2026-05-15 20:00:00",
                "Required_Operating_Duration_Hours": 2.0,
                "Required_Energy_kWh": 2.8,
                "Earliest_Available_Timestamp": "2026-05-15 16:00:00",
                "Latest_Completion_Timestamp": "2026-05-15 22:00:00",
                "Is_Interruptible": False,
                "Resident_Consent": True,
            },
            {
                "Request_ID": "REQ_2",
                "Request_Date": "2026-05-15",
                "Flat_ID": "FLT_305",
                "Flat_Number": "305",
                "Device_ID": "DEV_2",
                "Appliance_Name": "EV Charger",
                "Original_Start_Timestamp": "2026-05-15 19:00:00",
                "Original_End_Timestamp": "2026-05-15 21:00:00",
                "Required_Operating_Duration_Hours": 2.0,
                "Required_Energy_kWh": 6.4,
                "Earliest_Available_Timestamp": "2026-05-15 18:00:00",
                "Latest_Completion_Timestamp": "2026-05-16 06:00:00",
                "Is_Interruptible": True,
                "Resident_Consent": True,
            },
            {
                "Request_ID": "REQ_3",
                "Request_Date": "2026-05-15",
                "Flat_ID": "FLT_306",
                "Flat_Number": "306",
                "Device_ID": "DEV_3",
                "Appliance_Name": "Water Heater",
                "Original_Start_Timestamp": "2026-05-15 19:00:00",
                "Original_End_Timestamp": "2026-05-15 20:00:00",
                "Required_Operating_Duration_Hours": 1.0,
                "Required_Energy_kWh": 1.8,
                "Earliest_Available_Timestamp": "2026-05-15 05:00:00",
                "Latest_Completion_Timestamp": "2026-05-15 21:00:00",
                "Is_Interruptible": False,
                "Resident_Consent": False,
            },
        ]
    )
    tot = [8.0] * 24
    tot[18] = 20.0
    tot[19] = 24.0
    out = run_final_building_milp(
        forecast_date="2026-05-15",
        hourly_total_demand_kw=tot,
        requests_df=reqs_df,
        flats_df=flats_df,
        appliances_df=apps_df,
        flexibility_level="default",
    )
    assert out.status == "optimal"
    assert out.is_valid is True
    assert out.energy_conserved is True

    # Brute-force verify global minimum P_max across ALL 3 eligible flexible appliances
    best_pk = float("inf")
    base_bg = list(out.fixed_background_kw[:24])
    for s1 in range(16, 21):
        for s3 in range(5, 21):
            for ev_slots in itertools.combinations(range(18, 30), 2):
                ld = list(base_bg)
                ld[s1] += 1.4
                ld[s1 + 1] += 1.4
                ld[s3] += 1.8
                for h in ev_slots:
                    if h < 24:
                        ld[h] += 3.2
                best_pk = min(best_pk, max(ld))
    assert abs(out.optimized_peak_kw - best_pk) < 1e-2

    # Flexibility share preset ("low" 5%) selects subset without altering device power
    low_out = run_final_building_milp(
        forecast_date="2026-05-15",
        hourly_total_demand_kw=tot,
        requests_df=reqs_df,
        flats_df=flats_df,
        appliances_df=apps_df,
        flexibility_level="low",
    )
    assert low_out.status == "optimal"
    assert low_out.flexibility_level == "low"
    assert low_out.energy_conserved is True


@pytest.mark.unit
def test_final_email_allowlist_and_mocked_smtp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_final_building_settings(Path("configs/final_building.yaml"))
    cfg.paths.metadata_dir = tmp_path

    sample_rec = {
        "request_id": "REQ_TEST_1",
        "flat_number": "305",
        "appliance_name": "Washing Machine",
        "original_time": "18:00–20:00",
        "recommended_time": "14:00–16:00",
        "required_duration_hours": 2,
        "required_energy_kwh": 2.8,
    }
    subj, body = compose_recommendation_email(sample_rec)
    assert "Flat 305" in subj
    assert "INR" not in body and "$" not in body and "Rs" not in body

    # Reject unauthorized & dummy @example.com recipient
    rej = send_recommendation_email(
        recipient_email="resident.305@example.com",
        recommendation=sample_rec,
        cfg=cfg,
    )
    assert rej["status"] == "rejected_unauthorized_recipient"
    assert rej["submitted_to_smtp"] is False

    # Missing SMTP credentials must fail explicitly (never fake delivery)
    monkeypatch.setenv("SMTP_USERNAME", "")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "")
    miss = send_recommendation_email(
        recipient_email="atharvbhavsar99@gmail.com",
        recommendation=sample_rec,
        cfg=cfg,
    )
    assert miss["status"] == "failed_missing_credentials"
    assert miss["submitted_to_smtp"] is False

    # Mocked SMTP submission + duplicate prevention
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@test-domain.invalid")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "test-app-secret-1234")
    mock_smtp_inst = MagicMock()
    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_smtp_cls.return_value.__enter__.return_value = mock_smtp_inst
        sent = send_recommendation_email(
            recipient_email="atharvbhavsar99@gmail.com",
            recommendation=sample_rec,
            cfg=cfg,
        )
        assert sent["status"] == "submitted_to_smtp"
        assert sent["submitted_to_smtp"] is True
        mock_smtp_inst.send_message.assert_called_once()

        dup = send_recommendation_email(
            recipient_email="atharvbhavsar99@gmail.com",
            recommendation=sample_rec,
            cfg=cfg,
        )
        assert dup["status"] == "duplicate_prevented"

        # Per-flat owner HTML email (red original time, blue recommended date & time, flat-isolated)
        shifted_sample = [
            {**sample_rec, "resident_name": "Demo A", "floor_number": 3, "was_shifted": True},
            {
                **sample_rec,
                "request_id": "REQ_TEST_2",
                "flat_number": "306",
                "resident_name": "Demo B",
                "floor_number": 3,
                "appliance_name": "EV Charger",
                "was_shifted": True,
            },
        ]
        f_subj, f_txt, f_html = compose_flat_owner_email(
            flat_number="305", flat_recs=[shifted_sample[0]], forecast_date="2026-05-15"
        )
        assert "Flat 305" in f_subj
        assert "Flat 306" not in f_txt and "Flat 306" not in f_html
        assert "#dc2626" in f_html and "#1d4ed8" in f_html
        assert "2026-05-15" in f_html
        all_res = send_notifications_to_all(
            shifted_recs=shifted_sample,
            forecast_date="2026-05-15",
            optimization_id="OPT_TEST_1",
            cfg=cfg,
        )
        assert all_res["sent_count"] == 3
        assert all_res["recipients_targeted"] == 3
        assert all_res["flat_assignments"]["atharvbhavsar99@gmail.com"] == "305"
        assert all_res["flat_assignments"]["aq593715@gmail.com"] == "306"
        all_dup = send_notifications_to_all(
            shifted_recs=shifted_sample,
            forecast_date="2026-05-15",
            optimization_id="OPT_TEST_1",
            cfg=cfg,
        )
        assert all_dup["duplicate_count"] == 3


@pytest.mark.unit
def test_final_building_end_to_end_api_if_built() -> None:
    cfg = load_final_building_settings(Path("configs/final_building.yaml"))
    if not (cfg.paths.processed_dir / "hourly_building_consumption.parquet").exists():
        pytest.skip("Final building pipeline not yet built")

    app = create_app(load_default_forecasting_engine=False)
    with TestClient(app) as client:
        r_grid = client.get("/api/v1/final/building-grid?selected_date=2026-05-15&hour=19")
        assert r_grid.status_code == 200
        gjson = r_grid.json()
        assert gjson["total_flats"] == 200
        assert gjson["floors"] == 20
        assert "opted_in_flats" not in gjson
        assert "schedule_change_flats_count" in gjson
        assert "INR" not in r_grid.text

        r_prof = client.get("/api/v1/final/flats/305?selected_date=2026-05-15&hour=19")
        assert r_prof.status_code == 200
        pjson = r_prof.json()
        assert pjson["flat"]["flat_number"] == "305"
        assert len(pjson["appliances"]) >= 5

        r_fc_flat = client.post(
            "/api/v1/final/forecasts",
            json={"scope": "flat", "target_id": "2010", "forecast_date": "2026-05-15"},
        )
        assert r_fc_flat.status_code == 200
        assert len(r_fc_flat.json()["predictions"]) == 24
        assert r_fc_flat.json()["has_actuals"] is True

        r_fc_fut = client.post(
            "/api/v1/final/forecasts",
            json={"scope": "building", "forecast_date": "2026-06-01"},
        )
        assert r_fc_fut.status_code == 200
        assert r_fc_fut.json()["has_actuals"] is False

        r_opt = client.post("/api/v1/final/optimize", json={"forecast_date": "2026-05-15"})
        assert r_opt.status_code == 200
        ojson = r_opt.json()
        assert ojson["is_valid"] is True
        assert ojson["objective"] == "minimize_peak_demand_p_max"
        assert "INR" not in r_opt.text and "cost_savings" not in r_opt.text

        # Unauthorized email blocked with 403
        rec_id = ojson["device_recommendations"][0]["request_id"]
        r_bad_email = client.post(
            "/api/v1/final/email/send",
            json={"request_id": rec_id, "recipient_email": "unauthorized@example.com"},
        )
        assert r_bad_email.status_code == 403

        # PDF report downloads + preview-all
        r_prev_all = client.get("/api/v1/final/email/preview-all")
        assert r_prev_all.status_code == 200
        assert len(r_prev_all.json()["recipients"]) == 3

        r_pdf_flex = client.get(
            "/api/v1/final/reports/flexible-devices.pdf?forecast_date=2026-05-15"
        )
        assert r_pdf_flex.status_code == 200
        assert r_pdf_flex.content[:4] == b"%PDF"

        r_pdf_fc = client.get(
            "/api/v1/final/reports/demand-forecast.pdf?scope=building&forecast_date=2026-05-15"
        )
        assert r_pdf_fc.status_code == 200
        assert r_pdf_fc.content[:4] == b"%PDF"


@pytest.mark.unit
def test_final_future_forecasting_multi_horizon_and_optimization() -> None:
    cfg = load_final_building_settings(Path("configs/final_building.yaml"))
    if not (cfg.paths.processed_dir / "hourly_building_consumption.parquet").exists():
        pytest.skip("Final building pipeline not yet built")

    app = create_app(load_default_forecasting_engine=False)
    with TestClient(app) as client:
        # Historical testing date + last available dataset date
        for hdate in ("2026-05-15", "2026-05-31"):
            r_hist = client.post(
                "/api/v1/final/forecasts",
                json={"scope": "building", "forecast_date": hdate},
            )
            assert r_hist.status_code == 200
            hj = r_hist.json()
            assert hj["forecast_date"] == hdate
            assert hj["has_actuals"] is True
            assert len(hj["predictions"]) == 24
            assert hj["wape_pct"] is not None
            assert all(
                p["predicted_kw"] >= 10.0 and p["actual_kw"] is not None for p in hj["predictions"]
            )

        # Future horizons: +1d, +7d, +1 month, +6 months, 2027
        expected_tiers = [
            ("2026-06-01", 1, "short_term"),
            ("2026-06-07", 7, "short_term"),
            ("2026-06-30", 30, "medium_term"),
            ("2026-12-10", 193, "long_term"),
            ("2027-01-15", 229, "long_term"),
        ]
        for fdate, exp_days, exp_tier in expected_tiers:
            r_fut = client.post(
                "/api/v1/final/forecasts",
                json={"scope": "building", "forecast_date": fdate},
            )
            assert r_fut.status_code == 200
            fj = r_fut.json()
            assert fj["forecast_date"] == fdate
            assert fj["date_category"] == "future_forecast"
            assert fj["has_actuals"] is False
            assert fj["days_beyond_dataset"] == exp_days
            assert fj["horizon_tier"] == exp_tier
            assert fj["status_message"] == (
                "Actual electricity readings are not yet available for this date."
            )
            assert fj["mae_kw"] is None and fj["wape_pct"] is None and fj["r2_score"] is None
            assert fj["actual_peak_kw"] is None
            assert len(fj["predictions"]) == 24
            assert all(
                p["timestamp"].startswith(fdate)
                and p["predicted_kw"] >= 10.0
                and p["actual_kw"] is None
                for p in fj["predictions"]
            )
            assert fj["predicted_daily_kwh"] > 0.0
            assert len(fj["multi_horizon_eval"]) == 3

        # Individual flat forecasting in 2026 & 2027
        for fdate in ("2026-12-10", "2027-01-15"):
            r_flat = client.post(
                "/api/v1/final/forecasts",
                json={"scope": "flat", "target_id": "305", "forecast_date": fdate},
            )
            assert r_flat.status_code == 200
            flj = r_flat.json()
            assert flj["scope"] == "flat"
            assert flj["target_id"] == "305"
            assert flj["forecast_date"] == fdate
            assert flj["has_actuals"] is False
            assert len(flj["predictions"]) == 24
            assert all(
                p["predicted_kw"] >= 0.05 and p["actual_kw"] is None for p in flj["predictions"]
            )

        # Future peak optimization + future PDF export
        r_opt_fut = client.post("/api/v1/final/optimize", json={"forecast_date": "2026-12-10"})
        assert r_opt_fut.status_code == 200
        oj = r_opt_fut.json()
        assert oj["forecast_date"] == "2026-12-10"
        assert oj["uses_simulated_future_schedules"] is True
        assert oj["is_valid"] is True
        assert oj["energy_conserved"] is True
        assert oj["optimized_peak_kw"] <= oj["original_peak_kw"]

        r_pdf_fut = client.get(
            "/api/v1/final/reports/demand-forecast.pdf?scope=building&forecast_date=2026-12-10"
        )
        assert r_pdf_fut.status_code == 200
        assert r_pdf_fut.content[:4] == b"%PDF"

        # Invalid out-of-range date rejected cleanly
        r_bad = client.post(
            "/api/v1/final/forecasts",
            json={"scope": "building", "forecast_date": "2023-01-01"},
        )
        assert r_bad.status_code == 400
