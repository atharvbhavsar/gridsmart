"""End-to-end verification for 10 Dec 2026 extended dataset, forecasting, live gate, and MILP."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from backend.app import create_app
from backend.routers.final_building import get_final_service
from fastapi.testclient import TestClient


@pytest.mark.unit
def test_extended_dataset_to_dec10_and_forecast_dec11() -> None:
    svc = get_final_service()
    hb = pd.read_parquet(svc.cfg.paths.processed_dir / "hourly_building_consumption.parquet")
    hf = pd.read_parquet(svc.cfg.paths.processed_dir / "hourly_flat_consumption.parquet")

    assert str(hb["timestamp_start"].max()) == "2026-12-10 23:00:00"
    assert str(hf["timestamp_start"].max()) == "2026-12-10 23:00:00"
    assert hf["Flat_ID"].nunique() == 200

    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    today_ist = now_ist.strftime("%Y-%m-%d")
    fc = svc.generate_forecast(scope="building", forecast_date=today_ist)
    assert fc["forecast_date"] == today_ist
    assert len(fc["predictions"]) == 24


@pytest.mark.unit
def test_live_monitoring_date_gate_dynamic_milp_and_emails() -> None:
    client = TestClient(create_app())
    svc = get_final_service()
    mgr = svc.realtime

    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    today_ist = now_ist.strftime("%Y-%m-%d")
    yesterday_dt = now_ist.date() - timedelta(days=1)
    yesterday_ist = yesterday_dt.strftime("%Y-%m-%d")
    wrong_ref = (now_ist.date() - timedelta(days=2)).strftime("%Y-%m-%d")
    wrong_target = yesterday_ist

    # Incorrect date -> Live monitoring unavailable with exact guidance message
    r_bad = client.post(
        "/api/v1/final/live/forecast-selection",
        json={"reference_date": wrong_ref, "target_date": wrong_target},
    )
    assert r_bad.status_code == 200
    assert r_bad.json()["available"] is False
    assert "Live monitoring is not available for the selected date." in r_bad.json()["message"]

    # Correct reference date (yesterday -> today) -> Live monitoring available
    r_ok = client.post(
        "/api/v1/final/live/forecast-selection",
        json={"reference_date": yesterday_ist, "target_date": today_ist},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["available"] is True

    # Lower demand does NOT trigger MILP
    mgr.last_optimization = None
    mgr.trigger_lower_demand_demo(duration_ticks=2)
    snap_low = mgr.step_tick()
    assert snap_low["active_meters"] == 200
    assert round(sum(m["power_kw"] for m in snap_low["meters"]), 2) == snap_low["current_kw"]
    assert mgr.last_optimization is None

    # Significant surge triggers dynamic MILP + approved demo emails (same-day only)
    with patch("gridsmart.final_building.email_service.smtplib.SMTP") as mock_smtp:
        mock_smtp.return_value.__enter__.return_value.send_message.return_value = {}
        mgr.trigger_unexpected_surge(duration_ticks=4)
        mgr.step_tick()
        mgr.step_tick()
        assert mgr.last_optimization is not None
        assert mgr.last_optimization["status"] == "optimal"
        assert mgr.last_optimization["energy_conserved"] is True
        for rec in mgr.last_optimization["device_recommendations"]:
            assert "(+1d)" not in rec["recommended_time"]
            assert all(0 <= s < 24 for s in rec["recommended_slots"])
            if rec.get("was_shifted"):
                assert "earlier_optimized_time" in rec

        assert mgr.last_email_status is not None
        allowed_set = {
            "sajanbhoyar5@gmail.com",
            "sajanbhoyar3@gmail.com",
            "bhoyarsajan25@gmail.com",
        }
        for er in mgr.last_email_status["results"]:
            assert er["recipient_email"] in allowed_set
