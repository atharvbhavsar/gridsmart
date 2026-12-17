"""Tests for 200-flat virtual smart meters, Kafka streaming, dynamic MILP, and WebSockets."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from backend.app import create_app
from backend.routers.final_building import get_final_service
from fastapi.testclient import TestClient


@pytest.mark.unit
def test_realtime_200_meters_surge_milp_and_lower_demand() -> None:
    svc = get_final_service()
    mgr = svc.realtime

    # 1. Normal / lower-demand tick must NOT trigger dynamic MILP
    mgr.last_optimization = None
    mgr.trigger_lower_demand_demo(duration_ticks=2)
    snap_low = mgr.step_tick()
    assert snap_low["active_meters"] == 200
    assert snap_low["is_simulated"] is True
    assert snap_low["source"] == "VIRTUAL_SMART_METER"
    # Exact sum of all 200 flat readings equals building current_kw
    flat_sum = round(sum(r["power_kw"] for r in mgr.latest_flat_readings.values()), 2)
    assert snap_low["current_kw"] == flat_sum
    assert mgr.last_optimization is None

    # 2. Significant unexpected demand surge over persistence_required ticks triggers MILP + email
    with patch("gridsmart.final_building.email_service.smtplib.SMTP") as mock_smtp:
        mock_smtp.return_value.__enter__.return_value.send_message.return_value = {}
        mgr.trigger_unexpected_surge(duration_ticks=4)
        s1 = mgr.step_tick()
        assert s1["is_unexpected_surge"] is True
        s2 = mgr.step_tick()
        assert s2["is_unexpected_surge"] is True
        assert mgr.last_optimization is not None
        assert mgr.last_optimization["status"] == "optimal"
        assert mgr.last_optimization["energy_conserved"] is True
        assert mgr.last_optimization["appliances_rescheduled"] > 0
        assert mgr.last_email_status is not None
        assert (
            mgr.last_email_status["sent_count"] + mgr.last_email_status["duplicate_count"] >= 1
        )

        # Affected resident receives updated live payload
        sample_fid = next(
            r["flat_id"]
            for r in mgr.last_optimization["device_recommendations"]
            if r.get("was_shifted")
        )
        res_payload = mgr.get_resident_live_payload(sample_fid)
        assert res_payload["flat_reading"]["flat_id"] == sample_fid
        assert len(res_payload["recommendations"]) > 0


@pytest.mark.unit
def test_realtime_rest_and_websocket_endpoints() -> None:
    svc = get_final_service()
    svc.realtime.stop()
    svc.realtime._surge_ticks_remaining = 0
    client = TestClient(create_app())
    r = client.get("/api/v1/final/live/snapshot")
    assert r.status_code == 200
    body = r.json()
    assert body["active_meters"] == 200
    assert len(body["meters"]) == 200
    assert round(sum(m["power_kw"] for m in body["meters"]), 2) == body["current_kw"]
    for m in body["meters"][:10]:
        calc_kw = (m["voltage_v"] * m["current_a"] * m["power_factor"]) / 1000.0
        assert abs(m["power_kw"] - calc_kw) < 0.02
        assert m["cumulative_kwh"] >= 0

    m101 = client.get("/api/v1/final/live/meters/101")
    assert m101.status_code == 200
    assert m101.json()["meter_id"] == "MTR_101"

    # Resident WebSocket rejects invalid token
    from starlette.websockets import WebSocketDisconnect

    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/api/v1/final/ws/resident-live?token=invalid-token"),
    ):
        pass

    # Valid resident login + WebSocket receives only that resident's flat reading
    login_res = client.post(
        "/api/v1/final/auth/resident-login",
        json={"flat_number": "101", "password": "Resident@2026"},
    )
    assert login_res.status_code == 200
    tok = login_res.json()["session_token"]

    with client.websocket_connect(f"/api/v1/final/ws/resident-live?token={tok}") as ws:
        msg = ws.receive_json()
        svc.realtime.stop()
        fr = msg["flat_reading"]
        assert fr["flat_number"] == "101"
        assert fr["meter_id"] == "MTR_101"
        assert fr["power_kw"] > 0
        assert fr["cumulative_kwh"] >= 0
        calc_kw = (fr["voltage_v"] * fr["current_a"] * fr["power_factor"]) / 1000.0
        assert abs(fr["power_kw"] - calc_kw) < 0.02
        assert msg["is_simulated"] is True
