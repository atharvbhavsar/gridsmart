"""Automated unit, constraint, no-double-counting, and DB tests for Module 11."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from scripts.generate_device_scenarios import main as scenarios_cli_main
from sqlalchemy import create_engine, event, func, select

from gridsmart.db_models import (
    SCHEMA_NAME,
    Base,
    DatasetRecord,
    SimulatedDeviceRecord,
    SimulationScenarioRecord,
)
from gridsmart.exceptions import ConfigurationError, DatabaseConnectionError
from gridsmart.forecasting.db_store import save_forecast_response
from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_schemas import FlexibleDevice
from gridsmart.optimization.device_simulator import (
    compute_device_profiles_and_totals,
    generate_simulated_devices,
)
from gridsmart.optimization.scenario_store import fetch_flexible_scenario, save_flexible_scenario


def _make_forecast(background_kw: list[float] | None = None) -> ForecastResponse:
    vals = background_kw or [150000.0 + 40000.0 * (1 if 9 <= h <= 20 else 0) for h in range(24)]
    origin = datetime(2014, 7, 22, 0, 0, 0)
    pts = [
        ForecastPoint(
            horizon_step=i + 1,
            timestamp_start=origin + timedelta(hours=i),
            predicted_kw=float(v),
            predicted_kwh=float(v),
        )
        for i, v in enumerate(vals)
    ]
    return ForecastResponse(
        run_id="run-m11-test",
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
        summary_peak_kw=max(vals),
        summary_total_kwh=sum(vals),
        predictions=pts,
    )


@pytest.mark.unit
def test_load_device_settings_and_missing_file(tmp_path: Path) -> None:
    cfg = load_device_settings(Path("configs/devices.yaml"))
    assert cfg.simulation.random_seed == 42
    assert set(cfg.scenarios.keys()) == {"low", "medium", "high"}
    assert set(cfg.device_templates.keys()) == {
        "ev_charger",
        "washing_machine",
        "water_heater",
        "water_pump",
    }

    with pytest.raises(ConfigurationError):
        load_device_settings(tmp_path / "missing_devices.yaml")


@pytest.mark.unit
def test_flexible_device_schema_constraints() -> None:
    t0 = datetime(2014, 7, 22, 0, 0, 0)
    sched_ok = [0] * 24
    sched_ok[1], sched_ok[2] = 1, 1

    dev = FlexibleDevice(
        device_id="wm_001",
        device_type="washing_machine",
        rated_power_kw=100.0,
        required_energy_kwh=200.0,
        required_duration_hours=2,
        earliest_start_time=t0,
        completion_deadline=t0 + timedelta(hours=6),
        earliest_step=0,
        deadline_step=6,
        allowed_intervals=[0, 1, 2, 3, 4, 5],
        interruptible=False,
        is_overnight_window=True,
        original_schedule=sched_ok,
        enabled=True,
    )
    assert dev.is_simulated is True

    # Non-interruptible device with gap in schedule rejected
    sched_gap = [0] * 24
    sched_gap[1], sched_gap[3] = 1, 1
    with pytest.raises(ValidationError, match="non-contiguous"):
        FlexibleDevice(
            device_id="wm_gap",
            device_type="washing_machine",
            rated_power_kw=100.0,
            required_energy_kwh=200.0,
            required_duration_hours=2,
            earliest_start_time=t0,
            completion_deadline=t0 + timedelta(hours=6),
            earliest_step=0,
            deadline_step=6,
            allowed_intervals=[0, 1, 2, 3, 4, 5],
            interruptible=False,
            original_schedule=sched_gap,
            enabled=True,
        )

    # Active hours outside allowed_intervals rejected
    sched_bad = [0] * 24
    sched_bad[4], sched_bad[5] = 1, 1
    with pytest.raises(ValidationError, match="outside allowed_intervals"):
        FlexibleDevice(
            device_id="ev_oob",
            device_type="ev_charger",
            rated_power_kw=100.0,
            required_energy_kwh=200.0,
            required_duration_hours=2,
            earliest_start_time=t0,
            completion_deadline=t0 + timedelta(hours=4),
            earliest_step=0,
            deadline_step=4,
            allowed_intervals=[0, 1, 2, 3],
            interruptible=True,
            original_schedule=sched_bad,
            enabled=True,
        )

    # Energy mismatch rejected
    with pytest.raises(ValidationError, match="required_energy_kwh"):
        FlexibleDevice(
            device_id="wh_bad_kwh",
            device_type="water_heater",
            rated_power_kw=100.0,
            required_energy_kwh=250.0,
            required_duration_hours=2,
            earliest_start_time=t0,
            completion_deadline=t0 + timedelta(hours=6),
            earliest_step=0,
            deadline_step=6,
            allowed_intervals=[0, 1, 2, 3, 4, 5],
            interruptible=True,
            original_schedule=sched_ok,
            enabled=True,
        )

    # Disabled device with nonzero schedule rejected
    with pytest.raises(ValidationError, match="Disabled device"):
        FlexibleDevice(
            device_id="wp_dis",
            device_type="water_pump",
            rated_power_kw=100.0,
            required_energy_kwh=200.0,
            required_duration_hours=2,
            earliest_start_time=t0,
            completion_deadline=t0 + timedelta(hours=6),
            earliest_step=0,
            deadline_step=6,
            allowed_intervals=[0, 1, 2, 3, 4, 5],
            interruptible=False,
            original_schedule=sched_ok,
            enabled=False,
        )


@pytest.mark.unit
def test_scenario_reproducibility_levels_overnight_and_no_double_counting() -> None:
    cfg = load_device_settings(Path("configs/devices.yaml"))
    forecast = _make_forecast()

    low1 = generate_simulated_devices(forecast, cfg, scenario_level="low")
    low2 = generate_simulated_devices(forecast, cfg, scenario_level="low")
    med = generate_simulated_devices(forecast, cfg, scenario_level="medium")
    high = generate_simulated_devices(forecast, cfg, scenario_level="high")
    low_diff_seed = generate_simulated_devices(
        forecast, cfg, scenario_level="low", seed_override=99
    )

    assert low1.model_dump() == low2.model_dump()
    assert low1.flexible_total_kwh != low_diff_seed.flexible_total_kwh
    assert low1.device_count == 30
    assert med.device_count == 60
    assert high.device_count == 100
    assert low1.flexible_total_kwh < med.flexible_total_kwh < high.flexible_total_kwh

    assert high.is_simulated_devices is True
    assert any(d.is_overnight_window for d in med.devices)
    assert {d.device_type for d in low1.devices} == {
        "ev_charger",
        "washing_machine",
        "water_heater",
        "water_pump",
    }

    # Verify zero double counting and exact profile aggregation
    for h in range(24):
        expected_flex = sum(p.hourly_kw[h] for p in med.device_profiles)
        assert med.flexible_demand_kw[h] == pytest.approx(expected_flex)
        assert med.original_total_demand_kw[h] == pytest.approx(
            med.background_demand_kw[h] + med.flexible_demand_kw[h]
        )

    for dev, prof in zip(med.devices, med.device_profiles, strict=True):
        if not dev.enabled:
            assert prof.total_kwh == 0.0
            assert all(x == 0.0 for x in prof.hourly_kw)
        else:
            assert prof.total_kwh == pytest.approx(dev.required_energy_kwh)

    # Alternate custom schedule helper preserves device energy while recalculating cleanly
    alt_scheds = {}
    for d in low1.devices:
        if d.enabled:
            s = [0] * 24
            for step in d.allowed_intervals[: d.required_duration_hours]:
                s[step] = 1
            alt_scheds[d.device_id] = s
        else:
            alt_scheds[d.device_id] = [0] * 24

    alt_profs, alt_flex, alt_tot = compute_device_profiles_and_totals(
        low1.background_demand_kw, low1.devices, schedules_by_id=alt_scheds
    )
    assert sum(alt_flex) == pytest.approx(low1.flexible_total_kwh)
    assert sum(alt_tot) == pytest.approx(low1.original_total_kwh)
    assert len(alt_profs) == low1.device_count


@pytest.mark.unit
def test_scenario_db_persistence_fk_idempotency_and_alembic() -> None:
    cfg = load_device_settings(Path("configs/devices.yaml"))
    forecast = _make_forecast()
    scenario = generate_simulated_devices(forecast, cfg, scenario_level="low")

    db_engine = create_engine("sqlite:///:memory:")

    @event.listens_for(db_engine, "connect")
    def _enable_fk(dbapi_conn: object, _rec: object) -> None:
        cur = dbapi_conn.cursor()  # type: ignore[attr-defined]
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        Base.metadata.create_all(conn)

    # Missing parent forecast_runs raises DatabaseConnectionError (FK check)
    with pytest.raises(DatabaseConnectionError, match="Failed to persist scenario"):
        save_flexible_scenario(db_engine, scenario)

    now_utc = datetime.now(UTC)
    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        conn.execute(
            DatasetRecord.__table__.insert().values(
                dataset_id=forecast.dataset_id,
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
    save_forecast_response(db_engine, forecast)

    sid1 = save_flexible_scenario(db_engine, scenario)
    sid2 = save_flexible_scenario(db_engine, scenario)
    assert sid1 == sid2 == scenario.scenario_id

    fetched = fetch_flexible_scenario(db_engine, scenario.scenario_id)
    assert fetched is not None
    assert fetched.device_count == 30
    assert fetched.flexible_total_kwh == pytest.approx(scenario.flexible_total_kwh)

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).connect() as conn:
        sc_cnt = conn.execute(
            select(func.count()).select_from(SimulationScenarioRecord)
        ).scalar_one()
        dv_cnt = conn.execute(select(func.count()).select_from(SimulatedDeviceRecord)).scalar_one()
        assert sc_cnt == 1
        assert dv_cnt == 30
    db_engine.dispose()

    sql_buf = io.StringIO()
    al_cfg = Config("alembic.ini")
    al_cfg.output_buffer = sql_buf
    command.upgrade(al_cfg, "head", sql=True)
    ddl = sql_buf.getvalue()
    assert "CREATE TABLE gridsmart.simulation_scenarios" in ddl
    assert "CREATE TABLE gridsmart.simulated_devices" in ddl


@pytest.mark.unit
def test_scenarios_cli_execution_and_error_paths(tmp_path: Path) -> None:
    assert scenarios_cli_main(["--config", str(tmp_path / "missing.yaml")]) == 1
    assert scenarios_cli_main(["--config", "configs/devices.yaml"]) == 2

    forecast = _make_forecast()
    f_json = tmp_path / "forecast.json"
    f_json.write_text(forecast.model_dump_json(indent=2), encoding="utf-8")

    cfg_yaml = tmp_path / "devices.yaml"
    raw = Path("configs/devices.yaml").read_text(encoding="utf-8")
    out_dir = tmp_path / "scenarios_out"
    log_p = tmp_path / "logs" / "dev.jsonl"
    cfg_yaml.write_text(
        raw.replace(
            'scenarios_dir: "reports/scenarios"', f'scenarios_dir: "{out_dir.as_posix()}"'
        ).replace('log_file: "logs/flexible_loads.jsonl"', f'log_file: "{log_p.as_posix()}"'),
        encoding="utf-8",
    )

    rc = scenarios_cli_main(["--config", str(cfg_yaml), "--forecast-json", str(f_json)])
    assert rc == 0
    assert (out_dir / "scenario_low_2014_07_22.json").exists()
    assert (out_dir / "scenario_medium_2014_07_22.json").exists()
    assert (out_dir / "scenario_high_2014_07_22.json").exists()
    assert (out_dir / "device_profiles_2014_07_22.csv").exists()
    assert (out_dir / "scenario_summary_2014_07_22.md").exists()

    low_data = json.loads((out_dir / "scenario_low_2014_07_22.json").read_text(encoding="utf-8"))
    assert low_data["is_simulated_devices"] is True
