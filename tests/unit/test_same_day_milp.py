"""Tests verifying strict same-day MILP scheduling (no +1d rollover)."""

from __future__ import annotations

import pytest

from gridsmart.final_building.milp_optimizer import run_final_building_milp
from gridsmart.final_building.service import FinalBuildingService


@pytest.mark.unit
def test_milp_strictly_same_day_no_next_day_shift() -> None:
    svc = FinalBuildingService()
    res = svc.optimize_building(forecast_date="2026-05-15")
    assert res["status"] == "optimal"
    assert res["is_valid"] is True
    assert res["energy_conserved"] is True
    assert res["total_energy_before_kwh"] == res["total_energy_after_kwh"]

    for rec in res["device_recommendations"]:
        assert "(+1d)" not in rec["original_time"]
        assert "(+1d)" not in rec["recommended_time"]
        assert all(0 <= s < 24 for s in rec["recommended_slots"])
        assert len(rec["recommended_slots"]) == rec["required_duration_hours"]
        assert abs(rec["delivered_energy_kwh"] - rec["required_energy_kwh"]) < 0.05


@pytest.mark.unit
def test_milp_preserves_schedule_when_no_better_window_and_realtime_same_day() -> None:
    svc = FinalBuildingService()
    reqs = svc._df("reqs", "flexible_requests.parquet")
    flats = svc._df("flats", "flats_master.parquet")
    apps = svc._df("apps", "appliances_master.parquet")

    # Truly flat 24h demand above flexible load -> no peak reduction -> zero shifts
    flat_demand = [1000.0] * 24
    out_flat = run_final_building_milp(
        forecast_date="2026-05-15",
        hourly_total_demand_kw=flat_demand,
        requests_df=reqs,
        flats_df=flats,
        appliances_df=apps,
    )
    assert out_flat.energy_conserved is True
    assert out_flat.appliances_rescheduled == 0

    # Dynamic MILP with min_start_hour=20 protects earlier appliances & stays in 0..23
    fc = svc.generate_forecast(scope="building", forecast_date="2026-05-15")
    hourly = [float(p["predicted_kw"]) for p in fc["predictions"]]
    out_dyn = run_final_building_milp(
        forecast_date="2026-05-15",
        hourly_total_demand_kw=hourly,
        requests_df=reqs,
        flats_df=flats,
        appliances_df=apps,
        min_start_hour=20,
    )
    assert out_dyn.is_valid is True
    assert out_dyn.energy_conserved is True
    for rec in out_dyn.device_recommendations:
        assert "(+1d)" not in rec["recommended_time"]
        assert all(0 <= s < 24 for s in rec["recommended_slots"])
        if min(rec["original_slots"]) < 20:
            assert not rec["was_shifted"]
