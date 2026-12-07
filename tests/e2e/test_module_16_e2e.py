"""Module 16 end-to-end clean-environment, real-dataset demo, restart & failure tests."""

from __future__ import annotations

import json
import math
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml
from backend.app import create_app
from backend.config import load_api_settings
from fastapi.testclient import TestClient
from scripts.run_api_e2e import seed_sqlite_from_parquet
from sqlalchemy import create_engine, event

from gridsmart.db_models import SCHEMA_NAME, Base
from gridsmart.exceptions import ConfigurationError, DatabaseConnectionError, DataValidationError
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.pipeline import (
    CONTRACT_VERSION,
    OfflinePipelineConfig,
    OnlineReplayConfig,
    run_offline_pipeline,
    run_online_workflow,
)


def _write_clean_fixture_environment(tmp_path: Path) -> tuple[OfflinePipelineConfig, Path, Path]:
    """Create a complete verified 60-day 15-min UCI ZIP fixture & temporary YAML configs."""
    raw_dir = tmp_path / "data" / "raw"
    interim_dir = tmp_path / "data" / "interim"
    processed_dir = tmp_path / "data" / "processed"
    rep_dir = tmp_path / "reports"
    models_dir = tmp_path / "models" / "module_08"
    logs_dir = tmp_path / "logs"
    cfg_dir = tmp_path / "configs"
    for d in (raw_dir, interim_dir, processed_dir, rep_dir, models_dir, logs_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 60 days at 15-min intervals -> 5,760 rows -> 1,440 hourly points
    start_15m = datetime(2014, 1, 1, 0, 15, 0)
    total_steps = 60 * 96
    raw_txt = raw_dir / "LD2011_2014.txt"
    lines = ['"";"MT_001";"MT_002";"MT_003"']
    for step in range(total_steps):
        ts = start_15m + timedelta(minutes=15 * step)
        hour_phase = (step // 4) % 24
        base = 120.0 - 45.0 * math.cos(2.0 * math.pi * (hour_phase - 4) / 24.0)
        vals = [f"{(base + offset):.2f}".replace(".", ",") for offset in (10.0, 20.0, 30.0)]
        lines.append(f'"{ts:%Y-%m-%d %H:%M:%S}";"{vals[0]}";"{vals[1]}";"{vals[2]}"')
    raw_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")

    zip_path = raw_dir / "fixture.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(raw_txt, arcname="LD2011_2014.txt")

    def _dump_merged_yaml(name: str, overrides: dict[str, dict[str, object]]) -> Path:
        base = yaml.safe_load((Path("configs") / name).read_text(encoding="utf-8"))
        for section, vals in overrides.items():
            if isinstance(base.get(section), dict):
                base[section].update(vals)
            else:
                base[section] = vals
        p = cfg_dir / name
        p.write_text(yaml.safe_dump(base, sort_keys=False), encoding="utf-8")
        return p

    ing_cfg = _dump_merged_yaml(
        "ingestion.yaml",
        {
            "paths": {
                "raw_dir": str(raw_dir),
                "manifest_filename": "manifest.json",
                "checksum_filename": "SHA256SUMS.txt",
                "log_file": str(logs_dir / "ingestion.jsonl"),
            },
            "dataset": {"archive_filename": "fixture.zip", "raw_filename": "LD2011_2014.txt"},
            "download": {"max_retries": 1, "backoff_seconds": 0.0},
            "format": {"expected_customers": 3, "expected_rows": total_steps},
            "parser": {"chunk_size_rows": 2000, "strict": True},
        },
    )

    prof_cfg = _dump_merged_yaml(
        "profiling.yaml",
        {
            "input": {"raw_file": str(raw_txt), "sampling_minutes": 15},
            "outputs": {
                "report_dir": str(rep_dir / "profiling"),
                "figures_dir": str(rep_dir / "figures"),
                "log_file": str(logs_dir / "profiling.jsonl"),
            },
            "customer_selection": {
                "max_first_nonzero_timestamp": "2014-01-05 00:00:00",
                "min_last_nonzero_timestamp": "2014-02-25 00:00:00",
            },
        },
    )

    clean_cfg = _dump_merged_yaml(
        "cleaning.yaml",
        {
            "input": {
                "raw_file": str(raw_txt),
                "customer_profile_file": str(rep_dir / "profiling" / "customer_profile.csv"),
            },
            "outputs": {
                "interim_dir": str(interim_dir),
                "report_dir": str(rep_dir / "cleaning"),
                "log_file": str(logs_dir / "cleaning.jsonl"),
            },
            "window": {
                "start_timestamp": "2014-01-01 00:15:00",
                "end_timestamp": "2014-03-02 00:00:00",
                "train_end_timestamp": "2014-02-10 00:00:00",
            },
        },
    )

    tx_cfg = _dump_merged_yaml(
        "transformation.yaml",
        {
            "dataset": {"dataset_id": "fixture_community_e2e_v1"},
            "input": {
                "cleaned_parquet": str(interim_dir / "cleaned_community_load_15min.parquet"),
                "customer_profile_csv": str(rep_dir / "profiling" / "customer_profile.csv"),
                "cleaning_report_json": str(rep_dir / "cleaning" / "cleaning_quality_report.json"),
            },
            "outputs": {
                "processed_dir": str(processed_dir),
                "report_dir": str(rep_dir / "transformation"),
                "log_file": str(logs_dir / "transformation.jsonl"),
            },
        },
    )

    feat_cfg = _dump_merged_yaml(
        "features.yaml",
        {
            "dataset": {"dataset_id": "fixture_community_e2e_v1", "feature_version": "1.0.0"},
            "input": {
                "hourly_parquet": str(processed_dir / "community_load_hourly.parquet"),
                "transformation_report_json": str(
                    rep_dir / "transformation" / "transformation_report.json"
                ),
            },
            "outputs": {
                "processed_dir": str(processed_dir),
                "report_dir": str(rep_dir / "features"),
                "log_file": str(logs_dir / "features.jsonl"),
            },
        },
    )

    tune_cfg = _dump_merged_yaml(
        "tuning.yaml",
        {
            "input": {
                "hourly_parquet": str(processed_dir / "community_load_hourly.parquet"),
                "train_parquet": str(processed_dir / "features_train.parquet"),
                "validation_parquet": str(processed_dir / "features_validation.parquet"),
                "test_parquet": str(processed_dir / "features_test.parquet"),
                "feature_schema_json": str(rep_dir / "features" / "feature_schema.json"),
                "feature_config_yaml": str(feat_cfg),
            },
            "tuning": {
                "evaluate_direct_comparison": False,
                "xgboost_grid": [
                    {
                        "trial_id": "xgb_fixture_tiny",
                        "n_estimators": 15,
                        "learning_rate": 0.1,
                        "max_depth": 3,
                        "subsample": 0.9,
                        "colsample_bytree": 0.9,
                        "reg_lambda": 1.0,
                        "reg_alpha": 0.0,
                    }
                ],
                "random_forest_grid": [
                    {
                        "trial_id": "rf_fixture_tiny",
                        "n_estimators": 10,
                        "max_depth": 5,
                        "min_samples_leaf": 2,
                    }
                ],
            },
            "outputs": {
                "models_dir": str(models_dir),
                "report_dir": str(rep_dir / "tuning"),
                "figures_dir": str(rep_dir / "tuning" / "figures"),
                "log_file": str(logs_dir / "tuning.jsonl"),
            },
        },
    )

    engine_cfg = _dump_merged_yaml(
        "engine.yaml",
        {
            "model": {
                "model_dir": str(models_dir),
                "feature_schema_json": str(rep_dir / "features" / "feature_schema.json"),
                "feature_config_yaml": str(feat_cfg),
            },
            "data": {
                "default_hourly_parquet": str(processed_dir / "community_load_hourly.parquet"),
                "dataset_id": "fixture_community_e2e_v1",
            },
            "outputs": {
                "examples_dir": str(rep_dir / "forecast_engine"),
                "log_file": str(logs_dir / "forecast_engine.jsonl"),
            },
        },
    )

    return (
        OfflinePipelineConfig(
            ingestion_config_yaml=ing_cfg,
            profiling_config_yaml=prof_cfg,
            cleaning_config_yaml=clean_cfg,
            transformation_config_yaml=tx_cfg,
            features_config_yaml=feat_cfg,
            tuning_config_yaml=tune_cfg,
            run_ingestion_step=True,
        ),
        engine_cfg,
        rep_dir,
    )


def _sqlite_file_engine(db_path: Path):
    eng = create_engine(
        f"sqlite:///{db_path.resolve().as_posix()}", connect_args={"check_same_thread": False}
    )

    @event.listens_for(eng, "connect")
    def _fk_on(dbapi_conn, _rec) -> None:  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    Base.metadata.create_all(eng.execution_options(schema_translate_map={SCHEMA_NAME: None}))
    return eng


@pytest.mark.e2e
def test_clean_environment_full_e2e_pipeline_restart_and_api(tmp_path: Path) -> None:
    """Verify full offline -> DB -> online -> FastAPI CRUD/MILP -> restart -> report flow."""
    off_cfg, engine_cfg_path, rep_dir = _write_clean_fixture_environment(tmp_path)
    db_path = tmp_path / "gridsmart_e2e.sqlite"
    db_engine = _sqlite_file_engine(db_path)

    try:
        # 1. Offline pipeline (ingest -> profile -> clean -> transform/DB -> features -> model)
        off_report = run_offline_pipeline(
            off_cfg,
            db_engine=db_engine,
            output_report_path=rep_dir / "integration" / "offline_report.json",
        )
        assert off_report.overall_status == "completed"
        assert off_report.contract_version == CONTRACT_VERSION
        assert off_report.dataset_id == "fixture_community_e2e_v1"
        assert off_report.model_version in {
            "xgb_fixture_tiny",
            "rf_fixture_tiny",
            "linear_regression_baseline",
            "seasonal_naive_24h",
            "seasonal_naive_168h",
        }

        # 2. Online workflow (compat -> forecast -> peaks -> scenario -> MILP -> reports)
        test_origin = datetime(2014, 2, 25, 0, 0, 0)
        onl_out = run_online_workflow(
            OnlineReplayConfig(
                forecast_origin=test_origin,
                dataset_id="fixture_community_e2e_v1",
                engine_config_yaml=engine_cfg_path,
                scenario_level="medium",
            ),
            db_engine=db_engine,
            output_dir=rep_dir / "integration",
        )
        assert onl_out.execution_report.overall_status == "completed"
        assert len(onl_out.forecast.predictions) == 24
        assert onl_out.optimization.is_valid_schedule is True
        assert onl_out.optimization.flexible_energy_preserved is True
        assert onl_out.report_md_path is not None and onl_out.report_md_path.exists()

        # 3. Mount FastAPI app, create API device, run MILP, and download report
        api_cfg = load_api_settings()
        api_cfg = api_cfg.model_copy(
            update={
                "execution": api_cfg.execution.model_copy(
                    update={"default_dataset_id": "fixture_community_e2e_v1"}
                ),
                "paths": api_cfg.paths.model_copy(
                    update={
                        "engine_config_yaml": engine_cfg_path,
                        "reports_root": rep_dir,
                        "models_root": tmp_path / "models",
                        "log_file": tmp_path / "logs" / "api.jsonl",
                    }
                ),
            }
        )
        fc_engine = ForecastingEngine.from_config(engine_cfg_path)

        dev_payload = {
            "device_id": "fixture_ev_01",
            "device_type": "ev_charger",
            "rated_power_kw": 25.0,
            "required_duration_hours": 2,
            "allowed_intervals": [14, 15, 16, 17, 18, 19],
            "interruptible": False,
            "is_overnight_window": False,
            "original_schedule": [1 if h in (16, 17) else 0 for h in range(24)],
            "enabled": True,
        }

        app_instance_1 = create_app(
            api_settings=api_cfg, engine=db_engine, forecasting_engine=fc_engine
        )
        with TestClient(app_instance_1) as client1:
            assert client1.get("/ready").status_code == 200
            dev_res = client1.post("/api/v1/devices", json=dev_payload)
            assert dev_res.status_code == 201

            opt_res = client1.post(
                "/api/v1/optimization-runs",
                json={
                    "forecast_run_id": onl_out.forecast.run_id,
                    "scenario_level": "medium",
                    "use_registered_devices": True,
                },
            )
            assert opt_res.status_code == 201
            opt_json = opt_res.json()
            assert opt_json["status"] == "optimal"
            assert opt_json["flexible_energy_preserved"] is True
            persisted_opt_id = opt_json["optimization_id"]

            rep_res = client1.get("/api/v1/reports/system_integration")
            assert rep_res.status_code == 200
            assert onl_out.forecast.run_id in rep_res.json()["content"]
    finally:
        db_engine.dispose()

    # 4. Simulate application restart cleanly using a new Engine & new FastAPI app
    restarted_engine = _sqlite_file_engine(db_path)
    try:
        app_instance_2 = create_app(
            api_settings=api_cfg, engine=restarted_engine, forecasting_engine=fc_engine
        )
        with TestClient(app_instance_2) as client2:
            assert client2.get(f"/api/v1/forecasts/{onl_out.forecast.run_id}").status_code == 200
            assert client2.get(f"/api/v1/optimization-runs/{persisted_opt_id}").status_code == 200
            devs = client2.get("/api/v1/devices").json()["items"]
            assert any(d["device_id"] == "fixture_ev_01" for d in devs)
    finally:
        restarted_engine.dispose()


@pytest.mark.e2e
def test_real_dataset_approved_model_demonstration(tmp_path: Path) -> None:
    """Execute Module 16 online replay using the real processed dataset & approved model."""
    parquet_path = Path("data/processed/community_load_hourly.parquet")
    if not parquet_path.exists():
        pytest.skip("Real processed parquet not present")

    api_cfg = load_api_settings()
    db_path = tmp_path / "real_demo.sqlite"
    seed_sqlite_from_parquet(
        db_path=db_path,
        parquet_path=parquet_path,
        dataset_id=api_cfg.execution.default_dataset_id,
    )
    eng = _sqlite_file_engine(db_path)
    try:
        out = run_online_workflow(
            OnlineReplayConfig(
                forecast_origin=datetime(2014, 8, 26, 0, 0, 0),
                scenario_level="medium",
            ),
            db_engine=eng,
            output_dir=tmp_path / "integration",
        )
        assert out.execution_report.overall_status == "completed"
        assert out.forecast.model_version == "xgb_lr05_d4_n400_sub85_l1"
        assert out.optimization.status == "optimal"
        assert (out.optimization.peak_reduction_kw or 0.0) > 0.0
        assert out.optimization.flexible_energy_preserved is True
    finally:
        eng.dispose()


@pytest.mark.e2e
def test_module_16_failure_scenarios(tmp_path: Path) -> None:
    """Verify missing data, DB outage, bad model, bad device, infeasible MILP & API errors."""
    parquet_path = Path("data/processed/community_load_hourly.parquet")
    if not parquet_path.exists():
        pytest.skip("Real processed parquet not present")

    api_cfg = load_api_settings()
    db_path = tmp_path / "failures.sqlite"
    seed_sqlite_from_parquet(
        db_path=db_path,
        parquet_path=parquet_path,
        dataset_id=api_cfg.execution.default_dataset_id,
    )
    eng = _sqlite_file_engine(db_path)
    rep_out = tmp_path / "fail_reports"

    try:
        # 1. Incorrect / incompatible model version fails at validate_compatibility
        with pytest.raises(ConfigurationError, match="Model version mismatch"):
            run_online_workflow(
                OnlineReplayConfig(
                    forecast_origin=datetime(2014, 8, 26, 0, 0, 0),
                    expected_model_version="nonexistent_model_v999",
                ),
                db_engine=eng,
                output_dir=rep_out,
            )

        # 2. Missing historical data prior to 2000-01-01 fails cleanly
        with pytest.raises(DataValidationError, match="No lookback history"):
            run_online_workflow(
                OnlineReplayConfig(forecast_origin=datetime(2000, 1, 1, 0, 0, 0)),
                db_engine=eng,
                output_dir=rep_out,
            )

        # 3. Infeasible MILP (hard capacity limit far below demand) marks overall_status="failed"
        with pytest.raises(DataValidationError, match="infeasible"):
            run_online_workflow(
                OnlineReplayConfig(
                    forecast_origin=datetime(2014, 8, 26, 0, 0, 0),
                    scenario_level="medium",
                    hard_capacity_kw=100.0,
                ),
                db_engine=eng,
                output_dir=rep_out,
            )
        failed_jsons = list(rep_out.glob("pipeline_*_failed.json"))
        assert len(failed_jsons) == 3
        latest_failed = json.loads(sorted(failed_jsons)[-1].read_text(encoding="utf-8"))
        assert latest_failed["overall_status"] == "failed"

        # 4. Malformed devices & invalid API requests fail cleanly via FastAPI
        fc_engine = ForecastingEngine.from_config("configs/engine.yaml")
        app = create_app(api_settings=api_cfg, engine=eng, forecasting_engine=fc_engine)
        with TestClient(app) as client:
            bad_dev = client.post(
                "/api/v1/devices",
                json={
                    "device_id": "bad_dev_01",
                    "device_type": "ev_charger",
                    "rated_power_kw": 50.0,
                    "required_duration_hours": 2,
                    "allowed_intervals": [1, 2, 3],
                    "interruptible": False,
                    "is_overnight_window": False,
                    # Only 1 active hour instead of required 2 -> malformed
                    "original_schedule": [1 if h == 1 else 0 for h in range(24)],
                    "enabled": True,
                },
            )
            assert bad_dev.status_code == 422

            not_found_res = client.get("/api/v1/forecasts/does-not-exist-uuid")
            assert not_found_res.status_code == 404
            assert "request_id" in not_found_res.json()

            traversal_res = client.get("/api/v1/reports/..secret")
            assert traversal_res.status_code == 422
    finally:
        eng.dispose()

    # 5. Unavailable database fails cleanly on /ready (503) and in online workflow
    broken_eng = create_engine("sqlite:///does_not_exist_dir/missing.sqlite")
    with pytest.raises((DatabaseConnectionError, Exception)):
        run_online_workflow(
            OnlineReplayConfig(forecast_origin=datetime(2014, 8, 26, 0, 0, 0)),
            db_engine=broken_eng,
        )
    broken_app = create_app(
        api_settings=api_cfg, engine=broken_eng, load_default_forecasting_engine=False
    )
    with TestClient(broken_app) as client:
        ready_res = client.get("/ready")
        assert ready_res.status_code == 503
        assert ready_res.json()["status"] == "not_ready"
    broken_eng.dispose()
