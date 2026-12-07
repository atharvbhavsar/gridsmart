"""Automated unit, feasibility, validator, determinism, and DB tests for Module 12 MILP."""

from __future__ import annotations

import io
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from scripts.run_optimization import main as opt_cli_main
from sqlalchemy import create_engine, event, func, select

from gridsmart.db_models import SCHEMA_NAME, Base, DatasetRecord, OptimizationRunRecord
from gridsmart.exceptions import ConfigurationError, DatabaseConnectionError, DataValidationError
from gridsmart.forecasting.db_store import save_forecast_response
from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_schemas import FlexibleDevice, FlexibleLoadScenario
from gridsmart.optimization.device_simulator import (
    compute_device_profiles_and_totals,
    generate_simulated_devices,
)
from gridsmart.optimization.milp_config import OptimizationSettings, load_optimization_settings
from gridsmart.optimization.milp_optimizer import (
    _resolve_device_windows,
    optimize_peak_load,
    validate_optimized_schedule,
    verify_solver_available,
)
from gridsmart.optimization.optimization_store import fetch_optimization_run, save_optimization_run
from gridsmart.optimization.scenario_store import save_flexible_scenario


def _make_analytical_scenario() -> tuple[ForecastResponse, FlexibleLoadScenario]:
    bg = [100.0] * 10 + [200.0, 200.0] + [100.0] * 12
    origin = datetime(2014, 7, 22, 0, 0, 0)
    timestamps = [origin + timedelta(hours=h) for h in range(24)]
    forecast = ForecastResponse(
        run_id="run-m12-ana",
        dataset_id="uci_eld_2012_2014_community_v1",
        model_version="xgb_lr05_d4_n400_sub85_l1",
        model_family="xgboost",
        forecast_strategy="recursive",
        feature_version="1.0.0",
        execution_mode="historical_replay",
        forecast_origin=origin,
        horizon_hours=24,
        history_start=origin - timedelta(days=7),
        history_end=origin - timedelta(hours=1),
        history_rows_used=168,
        uncertainty_method="not_included_no_validated_intervals",
        summary_peak_kw=max(bg),
        summary_total_kwh=sum(bg),
        predictions=[
            ForecastPoint(
                horizon_step=h + 1,
                timestamp_start=timestamps[h],
                predicted_kw=bg[h],
                predicted_kwh=bg[h],
            )
            for h in range(24)
        ],
    )

    ev_sched = [0] * 24
    ev_sched[10], ev_sched[11] = 1, 1
    ev = FlexibleDevice(
        device_id="ev_1",
        device_type="ev_charger",
        rated_power_kw=50.0,
        required_energy_kwh=100.0,
        required_duration_hours=2,
        earliest_start_time=timestamps[0],
        completion_deadline=timestamps[23] + timedelta(hours=1),
        earliest_step=0,
        deadline_step=24,
        allowed_intervals=list(range(24)),
        interruptible=True,
        original_schedule=ev_sched,
        enabled=True,
    )

    wm_sched = [0] * 24
    wm_sched[10], wm_sched[11] = 1, 1
    wm = FlexibleDevice(
        device_id="wm_1",
        device_type="washing_machine",
        rated_power_kw=40.0,
        required_energy_kwh=80.0,
        required_duration_hours=2,
        earliest_start_time=timestamps[8],
        completion_deadline=timestamps[14] + timedelta(hours=1),
        earliest_step=8,
        deadline_step=15,
        allowed_intervals=list(range(8, 15)),
        interruptible=False,
        original_schedule=wm_sched,
        enabled=True,
    )

    pump_dis = FlexibleDevice(
        device_id="pump_dis",
        device_type="water_pump",
        rated_power_kw=60.0,
        required_energy_kwh=120.0,
        required_duration_hours=2,
        earliest_start_time=timestamps[0],
        completion_deadline=timestamps[23] + timedelta(hours=1),
        earliest_step=0,
        deadline_step=24,
        allowed_intervals=list(range(24)),
        interruptible=False,
        original_schedule=[0] * 24,
        enabled=False,
    )

    devices = [ev, wm, pump_dis]
    profs, flex_kw, total_kw = compute_device_profiles_and_totals(bg, devices)
    scenario = FlexibleLoadScenario(
        scenario_id="scen-m12-ana",
        run_id=forecast.run_id,
        dataset_id=forecast.dataset_id,
        model_version=forecast.model_version,
        scenario_level="low",
        random_seed=42,
        forecast_origin=origin,
        horizon_hours=24,
        timestamps=timestamps,
        modeling_assumptions="Constant rated power assumption",
        device_count=3,
        enabled_device_count=2,
        devices=devices,
        device_profiles=profs,
        background_demand_kw=bg,
        flexible_demand_kw=flex_kw,
        original_total_demand_kw=total_kw,
        background_total_kwh=sum(bg),
        flexible_total_kwh=sum(flex_kw),
        original_total_kwh=sum(total_kw),
        background_peak_kw=max(bg),
        original_peak_kw=max(total_kw),
    )
    return forecast, scenario


@pytest.mark.unit
def test_load_opt_settings_and_solver_available(tmp_path: Path) -> None:
    cfg = load_optimization_settings(Path("configs/optimization.yaml"))
    assert cfg.solver.name == "HiGHS"
    assert cfg.solver.threads == 1
    solver = verify_solver_available(cfg.solver)
    assert solver.available()

    with pytest.raises(ConfigurationError):
        load_optimization_settings(tmp_path / "missing_opt.yaml")


@pytest.mark.unit
def test_milp_optimal_peak_reduction_and_determinism() -> None:
    _, scenario = _make_analytical_scenario()
    cfg = load_optimization_settings(Path("configs/optimization.yaml"))

    res1 = optimize_peak_load(scenario, cfg)
    res2 = optimize_peak_load(scenario, cfg)

    assert res1.status == "optimal"
    assert res1.is_valid_schedule is True
    assert res1.flexible_energy_preserved is True
    assert res1.original_peak_kw == pytest.approx(290.0)
    # Background peak 200 kW at hours 10..11; both enabled loads shift away -> peak drops to 200 kW
    assert res1.optimized_peak_kw == pytest.approx(200.0)
    assert res1.peak_reduction_kw == pytest.approx(90.0)
    assert res1.optimized_peak_kw == pytest.approx(res2.optimized_peak_kw)
    assert res1.device_comparisons == res2.device_comparisons

    by_id = {c.device_id: c for c in res1.device_comparisons}
    # Disabled device strictly zero
    assert all(v == 0 for v in by_id["pump_dis"].optimized_schedule)
    assert by_id["pump_dis"].delivered_energy_kwh == 0.0
    # Enabled devices preserve exact energy
    assert by_id["ev_1"].delivered_energy_kwh == pytest.approx(100.0)
    assert by_id["wm_1"].delivered_energy_kwh == pytest.approx(80.0)
    # Non-interruptible wm_1 stays contiguous inside [8..14] and avoids hours 10 & 11
    wm_on = [t for t, v in enumerate(by_id["wm_1"].optimized_schedule) if v == 1]
    assert len(wm_on) == 2 and (wm_on[1] - wm_on[0]) == 1
    assert 10 not in wm_on and 11 not in wm_on


@pytest.mark.unit
def test_milp_infeasible_hard_cap_and_beyond_horizon_policy() -> None:
    _, scenario = _make_analytical_scenario()
    cfg = OptimizationSettings()

    # Background peak is 200 kW, so a 150 kW hard capacity cap is mathematically infeasible
    res_inf = optimize_peak_load(scenario, cfg, hard_capacity_override_kw=150.0)
    assert res_inf.status == "infeasible"
    assert res_inf.is_valid_schedule is False
    assert res_inf.optimized_peak_kw is None

    # Beyond-horizon policy: wm_1 has deadline_step=15 > 12h
    wm = scenario.devices[1]
    with pytest.raises(DataValidationError, match="extends beyond 12h horizon"):
        _resolve_device_windows(wm, horizon_hours=12, beyond_horizon_policy="reject")
    clipped_allowed, clipped_starts = _resolve_device_windows(
        wm, horizon_hours=12, beyond_horizon_policy="clip_to_horizon_if_feasible"
    )
    assert clipped_allowed == [8, 9, 10, 11]
    assert clipped_starts == [8, 9, 10]

    # Explicit structural infeasibility when allowed_intervals lacks contiguous block
    bad_ev = scenario.devices[0].model_copy(deep=True)
    wm_bad = wm.model_copy(update={"allowed_intervals": [8, 10, 12]})
    bad_scen = scenario.model_copy(update={"devices": [bad_ev, wm_bad, scenario.devices[2]]})
    res_struct = optimize_peak_load(bad_scen, cfg)
    assert res_struct.status == "infeasible"
    assert res_struct.is_valid_schedule is False


@pytest.mark.unit
def test_independent_validator_catches_all_violations() -> None:
    _, scenario = _make_analytical_scenario()
    good_scheds = {d.device_id: list(d.original_schedule) for d in scenario.devices}
    _, _, good_d = compute_device_profiles_and_totals(
        scenario.background_demand_kw, scenario.devices, schedules_by_id=good_scheds
    )
    assert (
        validate_optimized_schedule(
            scenario,
            schedules_by_id=good_scheds,
            solver_demand_kw=good_d,
            hard_capacity_kw=None,
        )
        == []
    )

    # Non-contiguous non-interruptible wm_1 flagged
    bad_wm = [0] * 24
    bad_wm[8], bad_wm[12] = 1, 1
    bad_scheds = {**good_scheds, "wm_1": bad_wm}
    viols = validate_optimized_schedule(
        scenario, schedules_by_id=bad_scheds, solver_demand_kw=good_d, hard_capacity_kw=None
    )
    assert any("non-contiguous" in v for v in viols)

    # Disabled device turned on flagged
    bad_dis = [0] * 24
    bad_dis[0], bad_dis[1] = 1, 1
    bad_scheds2 = {**good_scheds, "pump_dis": bad_dis}
    viols2 = validate_optimized_schedule(
        scenario, schedules_by_id=bad_scheds2, solver_demand_kw=good_d, hard_capacity_kw=None
    )
    assert any("Disabled device" in v for v in viols2)

    # Hard capacity exceeded flagged
    viols3 = validate_optimized_schedule(
        scenario, schedules_by_id=good_scheds, solver_demand_kw=good_d, hard_capacity_kw=250.0
    )
    assert any("exceeds hard limit" in v for v in viols3)


@pytest.mark.unit
def test_milp_on_module_11_medium_scenario_and_db_persistence(tmp_path: Path) -> None:
    dev_cfg = load_device_settings(Path("configs/devices.yaml"))
    forecast, _ = _make_analytical_scenario()
    # Smooth diurnal background curve (avoids artificial flat-plateau solver ties)
    bg = [200000.0 - 70000.0 * math.cos(2.0 * math.pi * (h - 3) / 24.0) for h in range(24)]
    forecast_big = forecast.model_copy(
        update={
            "run_id": "run-m12-big",
            "predictions": [
                p.model_copy(update={"predicted_kw": bg[i], "predicted_kwh": bg[i]})
                for i, p in enumerate(forecast.predictions)
            ],
            "summary_peak_kw": max(bg),
            "summary_total_kwh": sum(bg),
        }
    )
    med = generate_simulated_devices(forecast_big, dev_cfg, scenario_level="medium")
    opt_cfg = load_optimization_settings(Path("configs/optimization.yaml"))
    res = optimize_peak_load(med, opt_cfg)

    assert res.status == "optimal"
    assert res.is_valid_schedule is True
    assert res.flexible_energy_preserved is True
    assert res.optimized_peak_kw is not None
    assert res.optimized_peak_kw <= res.original_peak_kw

    # DB persistence, FK check, idempotency, Alembic 0005 DDL
    db_engine = create_engine("sqlite:///:memory:")

    @event.listens_for(db_engine, "connect")
    def _enable_fk(dbapi_conn: object, _rec: object) -> None:
        cur = dbapi_conn.cursor()  # type: ignore[attr-defined]
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        Base.metadata.create_all(conn)

    with pytest.raises(DatabaseConnectionError, match="Failed to persist optimization"):
        save_optimization_run(db_engine, res)

    now_utc = datetime.now(UTC)
    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        conn.execute(
            DatasetRecord.__table__.insert().values(
                dataset_id=forecast_big.dataset_id,
                dataset_name="synth",
                source_name="synth",
                source_url="https://example.invalid",
                timezone="UTC",
                timestamp_convention="hour_start",
                power_unit="kW",
                energy_unit="kWh",
                resolution_minutes=60,
                customer_count=10,
                customer_population_hash="abc",
                start_timestamp=datetime(2014, 7, 15),
                end_timestamp=datetime(2014, 7, 21, 23),
                row_count=168,
                is_simulated_community=True,
                processed_file_sha256="0" * 64,
                created_at_utc=now_utc,
                updated_at_utc=now_utc,
            )
        )
    save_forecast_response(db_engine, forecast_big)
    save_flexible_scenario(db_engine, med)

    oid1 = save_optimization_run(db_engine, res)
    oid2 = save_optimization_run(db_engine, res)
    assert oid1 == oid2 == res.optimization_id

    fetched = fetch_optimization_run(db_engine, res.optimization_id)
    assert fetched is not None
    assert fetched.optimized_peak_kw == pytest.approx(res.optimized_peak_kw)
    assert len(fetched.device_comparisons) == med.device_count

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).connect() as conn:
        cnt = conn.execute(select(func.count()).select_from(OptimizationRunRecord)).scalar_one()
        assert cnt == 1
    db_engine.dispose()

    sql_buf = io.StringIO()
    al_cfg = Config("alembic.ini")
    al_cfg.output_buffer = sql_buf
    command.upgrade(al_cfg, "head", sql=True)
    assert "CREATE TABLE gridsmart.optimization_runs" in sql_buf.getvalue()

    # Verify CLI execution
    assert opt_cli_main(["--config", str(tmp_path / "missing.yaml"), "--scenario-json", "x"]) == 1
    assert opt_cli_main(["--scenario-json", str(tmp_path / "missing.json")]) == 2

    scen_json = tmp_path / "med.json"
    out_json = tmp_path / "opt_out.json"
    scen_json.write_text(med.model_dump_json(indent=2), encoding="utf-8")
    rc = opt_cli_main(["--scenario-json", str(scen_json), "--output-json", str(out_json)])
    assert rc == 0
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["status"] == "optimal"
    assert payload["is_valid_schedule"] is True
