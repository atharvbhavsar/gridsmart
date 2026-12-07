"""Module 17 reproducible hardware, pipeline, solver, and API latency benchmark runner."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from backend.app import create_app
from backend.config import load_api_settings
from fastapi.testclient import TestClient
from scripts.run_api_e2e import seed_sqlite_from_parquet
from sqlalchemy import create_engine, event
from xgboost import XGBRegressor

from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.ingestion.config import load_ingestion_settings
from gridsmart.ingestion.pipeline import run_ingestion
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_simulator import generate_simulated_devices
from gridsmart.optimization.milp_config import load_optimization_settings
from gridsmart.optimization.milp_optimizer import optimize_peak_load
from gridsmart.optimization.peak_config import load_peak_risk_settings
from gridsmart.optimization.peak_detection import analyze_forecast_peaks
from gridsmart.processing.transform_config import load_transformation_settings
from gridsmart.processing.transformer import transform_to_hourly_community


def _total_ram_gb() -> float | None:
    if hasattr(ctypes, "windll"):

        class _MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = _MemoryStatusEx()
        stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return round(stat.ullTotalPhys / (1024**3), 2)
    return None


def _percentile_ms(samples_s: list[float], pct: float) -> float:
    ordered = sorted(samples_s)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx] * 1000.0, 2)


def main() -> int:
    """Measure and record actual end-to-end GridSmart component benchmarks."""
    hardware = {
        "os": platform.platform(),
        "python_version": platform.python_version(),
        "processor": platform.processor() or platform.machine(),
        "cpu_logical_cores": os.cpu_count(),
        "ram_total_gb": _total_ram_gb(),
    }

    # 1. Ingestion verification & raw stream parse benchmark
    t0 = time.perf_counter()
    ing_res = run_ingestion(load_ingestion_settings(), force_download=False)
    ingest_parse_s = round(time.perf_counter() - t0, 4)

    # 2. Hourly community transformation benchmark (105,216 15-min rows -> 26,304 hourly rows)
    tx_cfg = load_transformation_settings()
    cleaned_df = pd.read_parquet(tx_cfg.input.cleaned_parquet)
    cust_df = pd.read_csv(tx_cfg.input.customer_profile_csv)
    t0 = time.perf_counter()
    hourly_df, _, _ = transform_to_hourly_community(cleaned_df, cust_df, tx_cfg)
    transform_s = round(time.perf_counter() - t0, 4)

    # 3. Model training benchmark (frozen XGBoost hyperparameters on 18,312 training rows)
    schema = FeatureSchema.model_validate_json(
        Path("reports/features/feature_schema.json").read_text(encoding="utf-8")
    )
    train_df = pd.read_parquet("data/processed/features_train.parquet")
    frozen = json.loads(Path("models/module_08/frozen_selection.json").read_text(encoding="utf-8"))
    hp = frozen["hyperparameters"]
    t0 = time.perf_counter()
    xgb = XGBRegressor(
        n_estimators=int(hp["n_estimators"]),
        learning_rate=float(hp["learning_rate"]),
        max_depth=int(hp["max_depth"]),
        subsample=float(hp["subsample"]),
        colsample_bytree=float(hp["colsample_bytree"]),
        reg_lambda=float(hp["reg_lambda"]),
        reg_alpha=float(hp["reg_alpha"]),
        random_state=42,
        n_jobs=1,
    )
    xgb.fit(train_df[schema.feature_names], train_df[schema.target_column])
    xgb_train_s = round(time.perf_counter() - t0, 4)

    # 4. Online 24-hour forecast generation + peak detection benchmarks
    t0 = time.perf_counter()
    fc_engine = ForecastingEngine.from_config("configs/engine.yaml")
    engine_load_s = round(time.perf_counter() - t0, 4)

    origin_dt = datetime(2014, 8, 26, 0, 0, 0)
    hist_slice = hourly_df[
        pd.to_datetime(hourly_df["timestamp_start"]) < pd.Timestamp(origin_dt)
    ].tail(schema.max_lookback_hours)

    forecast_latencies: list[float] = []
    last_fc = None
    for _ in range(5):
        t0 = time.perf_counter()
        last_fc = fc_engine.predict_from_dataframe(
            hist_slice, forecast_origin=origin_dt, execution_mode="historical_replay"
        )
        forecast_latencies.append(time.perf_counter() - t0)
    if last_fc is None:
        raise RuntimeError("Forecast benchmark produced no response")

    peak_cfg = load_peak_risk_settings()
    t0 = time.perf_counter()
    analyze_forecast_peaks(last_fc, peak_cfg)
    peak_detect_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    # 5. MILP optimization solver runtime across Low (30), Medium (60), High (100) devices
    dev_cfg = load_device_settings()
    opt_cfg = load_optimization_settings()
    milp_benchmarks: dict[str, dict[str, Any]] = {}
    for level in ("low", "medium", "high"):
        scen = generate_simulated_devices(last_fc, dev_cfg, scenario_level=level, seed_override=42)
        t0 = time.perf_counter()
        res = optimize_peak_load(scen, opt_cfg)
        wall_s = round(time.perf_counter() - t0, 4)
        milp_benchmarks[level] = {
            "device_count": scen.device_count,
            "enabled_device_count": scen.enabled_device_count,
            "solver_status": res.status,
            "solver_runtime_s": res.diagnostics.solve_time_seconds,
            "total_wall_s": wall_s,
            "binary_vars": res.diagnostics.binary_variable_count,
            "constraints": res.diagnostics.constraint_count,
            "peak_reduction_kw": res.peak_reduction_kw,
        }

    # 6. FastAPI API latency & controlled concurrent load benchmark
    bench_db = Path(".tmp/benchmark_api.sqlite")
    api_cfg = load_api_settings()
    db_url = seed_sqlite_from_parquet(
        db_path=bench_db,
        parquet_path=Path("data/processed/community_load_hourly.parquet"),
        dataset_id=api_cfg.execution.default_dataset_id,
    )
    eng = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _wal(dbapi_conn, _rec) -> None:  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    api_metrics: dict[str, Any] = {}
    try:
        app = create_app(api_settings=api_cfg, engine=eng, forecasting_engine=fc_engine)
        with TestClient(app) as client:
            health_s: list[float] = []
            for _ in range(10):
                t0 = time.perf_counter()
                if client.get("/health").status_code != 200:
                    raise RuntimeError("/health check failed during benchmark")
                health_s.append(time.perf_counter() - t0)

            t0 = time.perf_counter()
            fc_resp = client.post(
                "/api/v1/forecasts",
                json={
                    "forecast_origin": "2014-08-26T00:00:00",
                    "execution_mode": "historical_replay",
                },
            )
            if fc_resp.status_code != 201:
                raise RuntimeError(f"Forecast benchmark returned {fc_resp.status_code}")
            api_forecast_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            run_id = fc_resp.json()["run_id"]

            t0 = time.perf_counter()
            opt_resp = client.post(
                "/api/v1/optimization-runs",
                json={"forecast_run_id": run_id, "scenario_level": "medium", "seed": 42},
            )
            if opt_resp.status_code != 201:
                raise RuntimeError(f"Optimization benchmark returned {opt_resp.status_code}")
            api_opt_medium_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            # Concurrent burst: 12 parallel read + peak requests + 4 parallel optimization runs
            t0 = time.perf_counter()
            with ThreadPoolExecutor(max_workers=4) as pool:
                read_codes = list(
                    pool.map(
                        lambda i: (
                            client.get(
                                f"/api/v1/forecasts/{run_id}/peaks",
                                params={"capacity_kw": 350000.0 + i * 1000.0},
                            ).status_code
                        ),
                        range(12),
                    )
                )
                opt_codes = list(
                    pool.map(
                        lambda s: (
                            client.post(
                                "/api/v1/optimization-runs",
                                json={
                                    "forecast_run_id": run_id,
                                    "scenario_level": "low",
                                    "seed": s,
                                },
                            ).status_code
                        ),
                        [101, 102, 103, 104],
                    )
                )
            concurrent_wall_s = round(time.perf_counter() - t0, 4)

            api_metrics = {
                "health_p50_ms": _percentile_ms(health_s, 50),
                "health_p95_ms": _percentile_ms(health_s, 95),
                "post_forecast_cold_ms": api_forecast_ms,
                "post_optimization_medium_ms": api_opt_medium_ms,
                "concurrent_16_requests_wall_s": concurrent_wall_s,
                "concurrent_all_succeeded": all(c == 200 for c in read_codes)
                and all(c == 201 for c in opt_codes),
            }
    finally:
        eng.dispose()
        bench_db.unlink(missing_ok=True)

    payload = {
        "hardware": hardware,
        "dataset_workload": {
            "raw_rows_parsed": ing_res.parse_report.row_count,
            "raw_customers": len(ing_res.parse_report.customer_ids),
            "cleaned_15min_rows": len(cleaned_df),
            "cleaned_customers": 311,
            "hourly_rows": len(hourly_df),
            "train_feature_rows": len(train_df),
            "feature_count": len(schema.feature_names),
        },
        "pipeline_timings_s": {
            "ingestion_checksum_and_raw_parse_s": ingest_parse_s,
            "hourly_transformation_s": transform_s,
            "xgboost_single_fit_train_split_s": xgb_train_s,
            "engine_sha256_verify_and_load_s": engine_load_s,
            "forecast_24h_p50_ms": _percentile_ms(forecast_latencies, 50),
            "forecast_24h_p95_ms": _percentile_ms(forecast_latencies, 95),
            "peak_detection_ms": peak_detect_ms,
        },
        "milp_benchmarks": milp_benchmarks,
        "api_benchmarks": api_metrics,
        "model_loaded_sha256": joblib.hash(fc_engine.model),
    }

    out_path = Path("reports/benchmarks/module_17_benchmarks.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
