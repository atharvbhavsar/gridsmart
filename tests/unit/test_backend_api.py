"""End-to-end REST API integration tests using FastAPI TestClient & isolated SQLite DB."""

from __future__ import annotations

import io
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from backend.app import create_app
from backend.config import load_api_settings
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sklearn.linear_model import LinearRegression
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool

from gridsmart.db_models import SCHEMA_NAME, Base, DatasetRecord, HourlyEnergyReading
from gridsmart.exceptions import ConfigurationError
from gridsmart.features.builder import build_feature_dataframe, split_chronological
from gridsmart.features.config import load_feature_settings
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.engine_config import EngineSettings
from gridsmart.forecasting.models import SklearnPipelineModel


def _build_test_environment(tmp_path: Path):
    """Create shared in-memory SQLite DB, 10-day hourly history, and trained ForecastingEngine."""
    feat_cfg = load_feature_settings(Path("configs/features.yaml"))
    hours = 24 * 10
    ts = pd.date_range("2014-07-14 00:00:00", periods=hours, freq="1h")
    vals = [
        200000.0 - 60000.0 * math.cos(2.0 * math.pi * (h % 24 - 3) / 24.0) for h in range(hours)
    ]
    hourly_df = pd.DataFrame(
        {
            "timestamp_start": ts,
            "avg_power_kw": vals,
            "is_complete_hour": np.ones(hours, dtype=np.int32),
            "completeness_ratio": np.ones(hours, dtype=np.float64),
            "imputed_cell_count": np.zeros(hours, dtype=np.int32),
            "dst_adjusted_intervals": np.zeros(hours, dtype=np.int32),
        }
    )

    feat_df, schema, _ = build_feature_dataframe(hourly_df, feat_cfg)
    train_df, _, _ = split_chronological(
        feat_df, feat_cfg.split, timestamp_col=schema.timestamp_column
    )
    model = SklearnPipelineModel(model_name="api_lin_model", estimator=LinearRegression()).fit(
        train_df[schema.feature_names], train_df[schema.target_column]
    )

    m_dir = tmp_path / "module_08"
    m_dir.mkdir(parents=True)
    joblib.dump(model, m_dir / "final_model.joblib")
    (m_dir / "frozen_selection.json").write_text(
        json.dumps(
            {
                "selected_trial_id": "api_lin_model",
                "selected_model_family": "linear_regression",
                "forecast_mode": "recursive",
            }
        ),
        encoding="utf-8",
    )
    (m_dir / "model_card.json").write_text(
        json.dumps({"selected_trial_id": "api_lin_model", "test_wape_pct": 1.23}),
        encoding="utf-8",
    )
    schema_path = tmp_path / "feature_schema.json"
    schema_path.write_text(schema.model_dump_json(indent=2), encoding="utf-8")

    eng_cfg = EngineSettings()
    eng_cfg.model.model_dir = m_dir
    eng_cfg.model.feature_schema_json = schema_path
    eng_cfg.model.feature_config_yaml = Path("configs/features.yaml")
    eng_cfg.outputs.log_file = tmp_path / "logs" / "eng.jsonl"
    fc_engine = ForecastingEngine.from_settings(eng_cfg)

    # Report artifacts for /metrics/* and /reports/*
    rep_root = tmp_path / "reports"
    (rep_root / "forecasting").mkdir(parents=True)
    (rep_root / "tuning").mkdir(parents=True)
    (rep_root / "optimization_eval").mkdir(parents=True)
    (rep_root / "testing").mkdir(parents=True)
    pd.DataFrame([{"rank": 1, "model_name": "api_lin_model", "wape_pct": 1.23}]).to_csv(
        rep_root / "forecasting" / "model_comparison.csv", index=False
    )
    pd.DataFrame([{"rank": 1, "model_name": "api_lin_model", "wape_pct": 1.45}]).to_csv(
        rep_root / "tuning" / "test_model_comparison.csv", index=False
    )
    (rep_root / "tuning" / "model_comparison_report.md").write_text(
        "# Tuning Report\nReal content.", encoding="utf-8"
    )
    pd.DataFrame(
        [{"scenario_level": "medium", "method": "milp", "mean_realized_red": 500.0}]
    ).to_csv(rep_root / "optimization_eval" / "summary_by_method_and_level.csv", index=False)
    pd.DataFrame([{"date": "2014-07-22", "method": "milp", "realized_red": 500.0}]).to_csv(
        rep_root / "optimization_eval" / "summary_by_day.csv", index=False
    )

    db_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(db_engine, "connect")
    def _enable_fk(dbapi_conn: object, _rec: object) -> None:
        cur = dbapi_conn.cursor()  # type: ignore[attr-defined]
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        Base.metadata.create_all(conn)
        now_utc = datetime.now(UTC)
        conn.execute(
            DatasetRecord.__table__.insert().values(
                dataset_id="uci_eld_2012_2014_community_v1",
                dataset_name="synth",
                source_name="uci",
                source_url="https://example.invalid",
                timezone="UTC",
                timestamp_convention="hour_start",
                power_unit="kW",
                energy_unit="kWh",
                resolution_minutes=60,
                customer_count=10,
                customer_population_hash="abc",
                start_timestamp=ts[0].to_pydatetime(),
                end_timestamp=ts[-1].to_pydatetime(),
                row_count=hours,
                is_simulated_community=True,
                processed_file_sha256="0" * 64,
                created_at_utc=now_utc,
                updated_at_utc=now_utc,
            )
        )
        conn.execute(
            HourlyEnergyReading.__table__.insert(),
            [
                {
                    "dataset_id": "uci_eld_2012_2014_community_v1",
                    "timestamp_start": ts[i].to_pydatetime(),
                    "avg_power_kw": float(vals[i]),
                    "energy_kwh": float(vals[i]),
                    "peak_15min_kw": float(vals[i] * 1.05),
                    "min_15min_kw": float(vals[i] * 0.95),
                    "customer_count": 10,
                    "observed_intervals": 4,
                    "expected_intervals": 4,
                    "completeness_ratio": 1.0,
                    "is_complete_hour": True,
                    "imputed_interval_count": 0,
                    "imputed_cell_count": 0,
                    "dst_adjusted_intervals": 0,
                    "suspicious_spike_count": 0,
                    "is_simulated_aggregate": True,
                }
                for i in range(hours)
            ],
        )

    api_cfg = load_api_settings(Path("configs/api.yaml"))
    api_cfg.paths.reports_root = rep_root
    api_cfg.paths.models_root = tmp_path
    api_cfg.paths.log_file = tmp_path / "logs" / "api.jsonl"
    return api_cfg, db_engine, fc_engine


@pytest.mark.unit
def test_api_all_17_endpoints_end_to_end(tmp_path: Path) -> None:
    api_cfg, db_engine, fc_engine = _build_test_environment(tmp_path)
    app = create_app(
        api_settings=api_cfg,
        engine=db_engine,
        forecasting_engine=fc_engine,
    )

    with TestClient(app) as client:
        # 1. /health and /ready + OpenAPI coverage check
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"
        assert "X-Request-ID" in r_health.headers

        r_ready = client.get("/ready")
        assert r_ready.status_code == 200
        assert r_ready.json()["status"] == "ready"

        openapi_paths = set(client.get("/openapi.json").json()["paths"].keys())
        expected_paths = {
            "/health",
            "/ready",
            "/api/v1/datasets",
            "/api/v1/history",
            "/api/v1/forecasts",
            "/api/v1/forecasts/{run_id}",
            "/api/v1/forecasts/{run_id}/peaks",
            "/api/v1/devices",
            "/api/v1/devices/{device_id}",
            "/api/v1/optimization-runs",
            "/api/v1/optimization-runs/{optimization_id}",
            "/api/v1/optimization-runs/{optimization_id}/schedule",
            "/api/v1/metrics/forecasting",
            "/api/v1/metrics/optimization",
            "/api/v1/reports/{report_id}",
        }
        assert expected_paths.issubset(openapi_paths)

        # 2. /api/v1/datasets and /api/v1/history (pagination & time filter)
        r_ds = client.get("/api/v1/datasets")
        assert r_ds.status_code == 200
        assert r_ds.json()["total"] == 1

        r_hist = client.get(
            "/api/v1/history",
            params={
                "start_timestamp": "2014-07-20T00:00:00",
                "end_timestamp": "2014-07-20T23:00:00",
                "limit": 10,
                "offset": 0,
            },
        )
        assert r_hist.status_code == 200
        assert r_hist.json()["total"] == 24
        assert len(r_hist.json()["items"]) == 10

        # Invalid history window -> 422
        r_bad_hist = client.get(
            "/api/v1/history",
            params={
                "start_timestamp": "2014-07-22T00:00:00",
                "end_timestamp": "2014-07-20T00:00:00",
            },
        )
        assert r_bad_hist.status_code == 422

        # 3. POST /api/v1/forecasts -> 201, repeat -> 200, GET -> 200, peaks -> 200
        r_fc1 = client.post(
            "/api/v1/forecasts",
            json={"forecast_origin": "2014-07-22T00:00:00", "execution_mode": "historical_replay"},
        )
        assert r_fc1.status_code == 201
        fc_data = r_fc1.json()
        run_id = fc_data["run_id"]
        assert len(fc_data["predictions"]) == 24
        assert fc_data["model_version"] == "api_lin_model"

        r_fc_dup = client.post(
            "/api/v1/forecasts",
            json={"forecast_origin": "2014-07-22T00:00:00", "execution_mode": "historical_replay"},
        )
        assert r_fc_dup.status_code == 200
        assert r_fc_dup.json()["run_id"] == run_id

        # Insufficient lookback -> 422
        r_fc_short = client.post(
            "/api/v1/forecasts",
            json={"forecast_origin": "2014-07-16T00:00:00", "execution_mode": "historical_replay"},
        )
        assert r_fc_short.status_code == 422

        r_fc_get = client.get(f"/api/v1/forecasts/{run_id}")
        assert r_fc_get.status_code == 200
        assert r_fc_get.json()["run_id"] == run_id

        r_peaks = client.get(f"/api/v1/forecasts/{run_id}/peaks", params={"capacity_kw": 250000.0})
        assert r_peaks.status_code == 200
        assert r_peaks.json()["run_id"] == run_id
        assert r_peaks.json()["configured_capacity_kw"] == pytest.approx(250000.0)

        # 4. Devices CRUD + Conflict + Validation
        sched = [0] * 24
        sched[15], sched[16] = 1, 1
        r_dev_create = client.post(
            "/api/v1/devices",
            json={
                "device_id": "api_ev_001",
                "device_type": "ev_charger",
                "rated_power_kw": 1000.0,
                "required_duration_hours": 2,
                "allowed_intervals": [0, 1, 2, 15, 16, 17],
                "interruptible": True,
                "original_schedule": sched,
                "enabled": True,
            },
        )
        assert r_dev_create.status_code == 201
        assert r_dev_create.json()["required_energy_kwh"] == pytest.approx(2000.0)

        # Duplicate -> 409
        r_dev_dup = client.post(
            "/api/v1/devices",
            json={
                "device_id": "api_ev_001",
                "device_type": "ev_charger",
                "rated_power_kw": 1000.0,
                "required_duration_hours": 2,
                "allowed_intervals": [0, 1, 2, 15, 16, 17],
                "interruptible": True,
                "original_schedule": sched,
                "enabled": True,
            },
        )
        assert r_dev_dup.status_code == 409

        r_dev_list = client.get("/api/v1/devices", params={"device_type": "ev_charger"})
        assert r_dev_list.status_code == 200
        assert r_dev_list.json()["total"] == 1

        r_dev_patch = client.patch(
            "/api/v1/devices/api_ev_001",
            json={"rated_power_kw": 1500.0},
        )
        assert r_dev_patch.status_code == 200
        assert r_dev_patch.json()["required_energy_kwh"] == pytest.approx(3000.0)

        # 5. Optimization Runs (using registered devices AND simulated fleet)
        r_opt = client.post(
            "/api/v1/optimization-runs",
            json={"forecast_run_id": run_id, "use_registered_devices": True},
        )
        assert r_opt.status_code == 201
        opt_data = r_opt.json()
        opt_id = opt_data["optimization_id"]
        assert opt_data["status"] == "optimal"
        assert opt_data["is_valid_schedule"] is True
        assert opt_data["flexible_energy_preserved"] is True

        r_opt_get = client.get(f"/api/v1/optimization-runs/{opt_id}")
        assert r_opt_get.status_code == 200
        r_opt_sched = client.get(f"/api/v1/optimization-runs/{opt_id}/schedule")
        assert r_opt_sched.status_code == 200
        assert len(r_opt_sched.json()["optimized_total_kw"]) == 24

        # Delete device -> 204, second delete -> 404
        assert client.delete("/api/v1/devices/api_ev_001").status_code == 204
        assert client.delete("/api/v1/devices/api_ev_001").status_code == 404

        # 6. Metrics & Reports + Path-traversal defense
        r_mf = client.get("/api/v1/metrics/forecasting")
        assert r_mf.status_code == 200
        assert r_mf.json()["selected_model"]["test_wape_pct"] == pytest.approx(1.23)

        r_mo = client.get("/api/v1/metrics/optimization")
        assert r_mo.status_code == 200
        assert r_mo.json()["total_db_optimization_runs"] == 1

        r_rep = client.get("/api/v1/reports/tuning_comparison")
        assert r_rep.status_code == 200
        assert "Real content." in r_rep.json()["content"]

        r_rep_opt = client.get(f"/api/v1/reports/{opt_id}")
        assert r_rep_opt.status_code == 200
        assert r_rep_opt.json()["content"]["optimization_id"] == opt_id

        assert client.get("/api/v1/reports/..%2Fsecrets").status_code in (404, 422)
        assert client.get("/api/v1/forecasts/unknown-id").status_code == 404

    db_engine.dispose()


@pytest.mark.unit
def test_api_cors_allowlist_api_key_auth_and_readiness_failure(tmp_path: Path) -> None:
    api_cfg, db_engine, _ = _build_test_environment(tmp_path)
    api_cfg.security.require_api_key = True
    api_cfg.security.api_key = SecretStr("top-secret-test-key")

    # No forecasting engine -> /ready should fail with 503
    app = create_app(
        api_settings=api_cfg,
        engine=db_engine,
        forecasting_engine=None,
        load_default_forecasting_engine=False,
    )
    with TestClient(app) as client:
        r_ready = client.get("/ready")
        assert r_ready.status_code == 503
        assert r_ready.json()["status"] == "not_ready"

        # Protected endpoint rejects missing/wrong key with 401
        assert client.get("/api/v1/datasets").status_code == 401
        assert client.get("/api/v1/datasets", headers={"X-API-Key": "wrong"}).status_code == 401

        # Valid key succeeds and explicit CORS allowlist echoes origin cleanly
        r_ok = client.get(
            "/api/v1/datasets",
            headers={"X-API-Key": "top-secret-test-key", "Origin": "http://localhost:5173"},
        )
        assert r_ok.status_code == 200
        assert r_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"

        r_bad_origin = client.get(
            "/api/v1/datasets",
            headers={"X-API-Key": "top-secret-test-key", "Origin": "https://evil.example"},
        )
        assert r_bad_origin.headers.get("access-control-allow-origin") is None

    db_engine.dispose()

    # Fail closed if require_api_key=true without a key
    bad_cfg_yaml = tmp_path / "bad_api.yaml"
    bad_cfg_yaml.write_text("security:\n  require_api_key: true\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="GRIDSMART_API_KEY"):
        load_api_settings(bad_cfg_yaml)

    # Alembic 0006 offline DDL verification
    sql_buf = io.StringIO()
    al_cfg = Config("alembic.ini")
    al_cfg.output_buffer = sql_buf
    command.upgrade(al_cfg, "head", sql=True)
    assert "CREATE TABLE gridsmart.api_devices" in sql_buf.getvalue()
