"""Automated unit, threshold boundary, unknown-capacity, and DB tests for Module 10."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from scripts.detect_peaks import main as peak_cli_main
from sqlalchemy import create_engine, event, func, select

from gridsmart.db_models import SCHEMA_NAME, Base, DatasetRecord, PeakAnalysisRecord
from gridsmart.exceptions import ConfigurationError, DatabaseConnectionError
from gridsmart.forecasting.db_store import save_forecast_response
from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.optimization.peak_config import (
    CapacityReferenceConfig,
    PeakRiskSettings,
    RiskThresholdsConfig,
    load_peak_risk_settings,
)
from gridsmart.optimization.peak_detection import analyze_forecast_peaks, classify_utilization
from gridsmart.optimization.peak_store import fetch_peak_analysis, save_peak_analysis


def _make_forecast_response(
    loads_kw: list[float],
    *,
    run_id: str = "run-test-001",
    dataset_id: str = "uci_eld_2012_2014_community_v1",
) -> ForecastResponse:
    assert len(loads_kw) == 24
    origin = datetime(2014, 7, 22, 0, 0, 0)
    points = [
        ForecastPoint(
            horizon_step=i + 1,
            timestamp_start=origin + timedelta(hours=i),
            predicted_kw=float(val),
            predicted_kwh=float(val),
        )
        for i, val in enumerate(loads_kw)
    ]
    return ForecastResponse(
        run_id=run_id,
        dataset_id=dataset_id,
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
        summary_peak_kw=max(loads_kw),
        summary_total_kwh=sum(loads_kw),
        predictions=points,
    )


@pytest.mark.unit
def test_load_peak_risk_settings_and_threshold_validation(tmp_path: Path) -> None:
    cfg = load_peak_risk_settings(Path("configs/peak_risk.yaml"))
    assert cfg.capacity.configured_capacity_kw == pytest.approx(360000.0)
    assert cfg.capacity.is_simulated_capacity is True
    assert cfg.thresholds.high_pct == 75.0
    assert cfg.thresholds.critical_pct == 90.0
    assert cfg.thresholds.overload_pct == 100.0

    with pytest.raises(ConfigurationError):
        load_peak_risk_settings(tmp_path / "missing_peak.yaml")

    bad_yaml = tmp_path / "bad_thresholds.yaml"
    bad_yaml.write_text(
        "thresholds:\n  high_pct: 95.0\n  critical_pct: 90.0\n  overload_pct: 100.0\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="Invalid peak risk configuration"):
        load_peak_risk_settings(bad_yaml)


@pytest.mark.unit
def test_threshold_classification_exact_boundaries() -> None:
    th = RiskThresholdsConfig(high_pct=75.0, critical_pct=90.0, overload_pct=100.0)
    assert classify_utilization(0.0, th) == "normal"
    assert classify_utilization(74.999, th) == "normal"
    assert classify_utilization(75.0, th) == "high"
    assert classify_utilization(89.999, th) == "high"
    assert classify_utilization(90.0, th) == "critical"
    assert classify_utilization(100.0, th) == "critical"
    assert classify_utilization(100.001, th) == "overload"


@pytest.mark.unit
def test_peak_ties_multiple_periods_exceedances_and_load_factor() -> None:
    # Capacity = 100 kW
    # Morning peak period: steps 8, 9, 10 (80, 92, 85 -> critical)
    # Evening peak period: steps 18, 19, 20, 21 (88, 110, 110, 95 -> overload at 19 & 20)
    # Tied peak at steps 19 & 20 (110.0 kW); min at step 4 (20.0 kW)
    loads = [50.0] * 24
    loads[3] = 20.0
    loads[7], loads[8], loads[9] = 80.0, 92.0, 85.0
    loads[17], loads[18], loads[19], loads[20] = 88.0, 110.0, 110.0, 95.0

    forecast = _make_forecast_response(loads)
    settings = PeakRiskSettings(
        capacity=CapacityReferenceConfig(
            configured_capacity_kw=100.0,
            is_simulated_capacity=True,
            capacity_label="Test simulated capacity",
        )
    )
    res = analyze_forecast_peaks(forecast, settings)

    assert res.run_id == forecast.run_id
    assert res.peak_kw == pytest.approx(110.0)
    assert res.peak_horizon_steps == [19, 20]
    assert len(res.peak_timestamps) == 2
    assert res.min_kw == pytest.approx(20.0)
    assert res.min_timestamps == [datetime(2014, 7, 22, 3, 0, 0)]
    expected_avg = sum(loads) / 24.0
    assert res.average_kw == pytest.approx(expected_avg)
    assert res.load_factor == pytest.approx(expected_avg / 110.0)
    assert res.load_factor_status == "defined"

    assert res.capacity_known is True
    assert res.is_simulated_capacity is True
    assert res.overall_risk_level == "overload"
    assert res.high_risk_hour_count == 7
    assert res.exceedance_hour_count == 2
    assert res.max_utilization_pct == pytest.approx(110.0)
    assert res.max_excess_kw == pytest.approx(10.0)

    assert len(res.peak_periods) == 2
    assert res.peak_periods[0].duration_hours == 3
    assert res.peak_periods[0].highest_risk_level == "critical"
    assert res.peak_periods[1].duration_hours == 4
    assert res.peak_periods[1].highest_risk_level == "overload"

    assert len(res.exceedance_events) == 1
    assert res.exceedance_events[0].duration_hours == 2
    assert res.exceedance_events[0].total_excess_kwh == pytest.approx(20.0)

    codes = {w.code for w in res.warnings}
    assert "TIED_PEAK_TIMESTAMPS" in codes
    assert "SIMULATED_CAPACITY_EXCEEDANCE" in codes
    assert "SIMULATED_CRITICAL_UTILIZATION" in codes
    assert "SIMULATED_HIGH_UTILIZATION" in codes


@pytest.mark.unit
def test_unknown_capacity_and_zero_peak_handling() -> None:
    loads = [100.0 + i * 5.0 for i in range(24)]
    forecast = _make_forecast_response(loads)
    settings = PeakRiskSettings(
        capacity=CapacityReferenceConfig(
            configured_capacity_kw=None,
            is_simulated_capacity=True,
        )
    )
    res = analyze_forecast_peaks(forecast, settings)
    assert res.capacity_known is False
    assert res.is_simulated_capacity is False
    assert res.overall_risk_level == "unknown_capacity"
    assert res.max_utilization_pct is None
    assert res.max_excess_kw is None
    assert res.peak_periods == []
    assert res.exceedance_events == []
    assert all(
        a.utilization_pct is None and a.risk_level == "unknown_capacity"
        for a in res.hourly_assessments
    )
    assert [w.code for w in res.warnings] == ["CAPACITY_UNKNOWN"]

    # Zero-peak series guards load_factor cleanly without division by zero
    zero_res = analyze_forecast_peaks(_make_forecast_response([0.0] * 24), settings)
    assert zero_res.load_factor is None
    assert zero_res.load_factor_status == "undefined_zero_peak_demand"


@pytest.mark.unit
def test_peak_db_persistence_fk_idempotency_and_alembic() -> None:
    loads = [200.0 + (i % 6) * 40.0 for i in range(24)]
    forecast = _make_forecast_response(loads, run_id="run-db-10")
    settings = PeakRiskSettings(
        capacity=CapacityReferenceConfig(configured_capacity_kw=380.0, is_simulated_capacity=True)
    )
    res = analyze_forecast_peaks(forecast, settings)

    db_engine = create_engine("sqlite:///:memory:")

    @event.listens_for(db_engine, "connect")
    def _enable_fk(dbapi_conn: object, _rec: object) -> None:
        cur = dbapi_conn.cursor()  # type: ignore[attr-defined]
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        Base.metadata.create_all(conn)

    # Missing parent forecast_runs/datasets triggers FK violation
    with pytest.raises(DatabaseConnectionError, match="Failed to persist peak analysis"):
        save_peak_analysis(db_engine, res)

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

    aid1 = save_peak_analysis(db_engine, res)
    aid2 = save_peak_analysis(db_engine, res)
    assert aid1 == aid2 == res.analysis_id

    fetched = fetch_peak_analysis(db_engine, res.analysis_id)
    assert fetched is not None
    assert fetched.run_id == forecast.run_id
    assert fetched.peak_kw == pytest.approx(res.peak_kw)
    assert len(fetched.hourly_assessments) == 24

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).connect() as conn:
        cnt = conn.execute(select(func.count()).select_from(PeakAnalysisRecord)).scalar_one()
        assert cnt == 1
    db_engine.dispose()

    # Alembic 0003 offline SQL DDL verification
    sql_buf = io.StringIO()
    al_cfg = Config("alembic.ini")
    al_cfg.output_buffer = sql_buf
    command.upgrade(al_cfg, "head", sql=True)
    assert "CREATE TABLE gridsmart.peak_analyses" in sql_buf.getvalue()


@pytest.mark.unit
def test_peak_cli_execution_and_error_paths(tmp_path: Path) -> None:
    assert peak_cli_main(["--config", str(tmp_path / "missing.yaml")]) == 1
    assert peak_cli_main(["--config", "configs/peak_risk.yaml"]) == 2

    forecast = _make_forecast_response([150000.0 + i * 10000.0 for i in range(24)])
    f_json = tmp_path / "forecast.json"
    out_json = tmp_path / "peak_out.json"
    f_json.write_text(forecast.model_dump_json(indent=2), encoding="utf-8")

    rc = peak_cli_main(
        [
            "--config",
            "configs/peak_risk.yaml",
            "--forecast-json",
            str(f_json),
            "--output-json",
            str(out_json),
        ]
    )
    assert rc == 0
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["run_id"] == forecast.run_id
    assert payload["overall_risk_level"] == "overload"
    assert payload["is_simulated_capacity"] is True
