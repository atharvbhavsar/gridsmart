"""Module 17 security hardening, concurrency, and critical-logic coverage tests."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from backend.app import create_app
from backend.repositories import GridSmartRepository
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from tests.unit.test_backend_api import _build_test_environment

from gridsmart.exceptions import (
    ChecksumVerificationError,
    ConfigurationError,
    DatabaseConnectionError,
    DataValidationError,
)
from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.engine_config import EngineModelConfig, EngineSettings
from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.ingestion.manifest import compute_sha256
from gridsmart.logging import JsonFormatter
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_simulator import generate_simulated_devices
from gridsmart.optimization.milp_config import load_optimization_settings
from gridsmart.optimization.milp_optimizer import optimize_peak_load
from gridsmart.pipeline.contracts import (
    PipelineExecutionReport,
    PipelineStepResult,
    compare_optimization_scenarios,
    validate_feature_model_compatibility,
    validate_optimization_traceability,
    validate_scenario_compatibility,
)
from gridsmart.processing.cleaner import (
    CleaningArtifacts,
    QualitySnapshot,
    ReconciliationSummary,
)
from gridsmart.processing.validation import validate_cleaned_artifacts


@pytest.mark.unit
def test_model_deserialization_blocks_tampering_and_untrusted_artifacts(tmp_path: Path) -> None:
    """ForecastingEngine must verify SHA-256 and block tampered .joblib before loading."""
    m_dir = tmp_path / "m08"
    m_dir.mkdir(parents=True)
    model_path = m_dir / "final_model.joblib"
    # Serialize a non-model dict first, then record valid SHA-256
    joblib.dump({"not_a_model": True}, model_path)
    sha = compute_sha256(model_path)

    sel_path = m_dir / "frozen_selection.json"
    schema_path = tmp_path / "feature_schema.json"
    schema = FeatureSchema(
        schema_version="1.0",
        dataset_id="ds_test",
        feature_version="1.0.0",
        timestamp_column="timestamp_start",
        target_column="avg_power_kw",
        target_unit="kW",
        max_lookback_hours=168,
        feature_names=["hour_of_day"],
        features=[],
    )
    schema_path.write_text(schema.model_dump_json(), encoding="utf-8")

    cfg = EngineSettings(
        model=EngineModelConfig(
            model_dir=m_dir,
            final_model_filename="final_model.joblib",
            frozen_selection_filename="frozen_selection.json",
            feature_schema_json=schema_path,
            feature_config_yaml=Path("configs/features.yaml"),
            require_verified_checksum=True,
        )
    )

    # 1. Missing model_artifact_sha256 with require_verified_checksum=True fails BEFORE joblib.load
    sel_path.write_text(
        json.dumps(
            {
                "selected_trial_id": "t1",
                "selected_model_family": "linear",
                "forecast_mode": "recursive",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="missing 'model_artifact_sha256'"):
        ForecastingEngine.from_settings(cfg)

    # 2. Tampered model bytes trigger ChecksumVerificationError BEFORE joblib.load
    sel_path.write_text(
        json.dumps(
            {
                "selected_trial_id": "t1",
                "selected_model_family": "linear",
                "forecast_mode": "recursive",
                "model_artifact_sha256": sha,
            }
        ),
        encoding="utf-8",
    )
    model_path.write_bytes(b"TAMPERED_MALICIOUS_BYTES_NOT_EVEN_PICKLE")
    with pytest.raises(ChecksumVerificationError):
        ForecastingEngine.from_settings(cfg)

    # 3. Path traversal filename outside model_dir fails cleanly
    bad_cfg = cfg.model_copy(
        update={
            "model": cfg.model.model_copy(update={"final_model_filename": "../../outside.joblib"})
        }
    )
    outside = tmp_path.parent / "outside.joblib"
    outside.write_bytes(b"placeholder")
    try:
        with pytest.raises((ConfigurationError, FileNotFoundError)):
            ForecastingEngine.from_settings(bad_cfg)
    finally:
        outside.unlink(missing_ok=True)


@pytest.mark.unit
def test_structured_logging_redacts_secrets() -> None:
    fmt = JsonFormatter(include_timestamp=True)
    record = logging.LogRecord(
        name="gridsmart.security_test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="auth_check",
        args=(),
        exc_info=None,
    )
    record.api_key = "top-secret-key"
    record.postgres_password = "db-password-value"
    record.nested = {"authorization": "Bearer abc", "safe_metric": 42}
    formatted = fmt.format(record)
    assert "top-secret-key" not in formatted
    assert "db-password-value" not in formatted
    assert "Bearer abc" not in formatted
    assert "[REDACTED]" in formatted
    assert "42" in formatted


@pytest.mark.unit
def test_api_payload_size_guard_security_headers_and_concurrency(tmp_path: Path) -> None:
    """Verify HTTP 413 oversized protection, security headers, and concurrent requests."""
    from sqlalchemy import event

    from gridsmart.db_models import SCHEMA_NAME, Base, DatasetRecord, HourlyEnergyReading

    api_cfg, mem_engine, fc_engine = _build_test_environment(tmp_path)
    # Copy seeded fixture DB into a thread-safe WAL file SQLite pool for real concurrency testing
    file_db = tmp_path / "concurrent_api.sqlite"
    db_engine = create_engine(
        f"sqlite:///{file_db.resolve().as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(db_engine, "connect")
    def _wal_pragma(dbapi_conn, _rec) -> None:  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    mapped_src = mem_engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
    mapped_dst = db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
    Base.metadata.create_all(mapped_dst)
    with mapped_src.connect() as sconn, mapped_dst.begin() as dconn:
        for tbl in (DatasetRecord.__table__, HourlyEnergyReading.__table__):
            rows = [dict(r) for r in sconn.execute(tbl.select()).mappings().all()]
            if rows:
                dconn.execute(tbl.insert(), rows)
    mem_engine.dispose()

    api_cfg.server.max_request_bytes = 2048
    app = create_app(api_settings=api_cfg, engine=db_engine, forecasting_engine=fc_engine)

    try:
        with TestClient(app) as client:
            # 1. Security headers on API endpoints
            r_ds = client.get("/api/v1/datasets")
            assert r_ds.status_code == 200
            assert r_ds.headers["X-Content-Type-Options"] == "nosniff"
            assert r_ds.headers["X-Frame-Options"] == "DENY"
            assert r_ds.headers["Referrer-Policy"] == "no-referrer"
            assert r_ds.headers["Cache-Control"] == "no-store"

            # 2. Oversized payload > 2048 bytes -> HTTP 413 PAYLOAD_TOO_LARGE
            huge_body = {"device_id": "x" * 2500}
            r_413 = client.post("/api/v1/devices", json=huge_body)
            assert r_413.status_code == 413
            assert r_413.json()["error_code"] == "PAYLOAD_TOO_LARGE"
            assert "X-Request-ID" in r_413.headers

            # 3. Malformed header Content-Length -> HTTP 400
            r_bad_cl = client.post(
                "/api/v1/devices",
                content=b"{}",
                headers={"Content-Length": "not-an-int"},
            )
            assert r_bad_cl.status_code == 400

            # 4. Concurrent read/write workload across threads
            fc_res = client.post(
                "/api/v1/forecasts",
                json={
                    "forecast_origin": "2014-07-22T00:00:00",
                    "execution_mode": "historical_replay",
                },
            )
            assert fc_res.status_code == 201
            run_id = fc_res.json()["run_id"]

            def _hit_peaks(cap: float) -> int:
                return client.get(
                    f"/api/v1/forecasts/{run_id}/peaks", params={"capacity_kw": cap}
                ).status_code

            def _hit_opt(idx: int) -> int:
                return client.post(
                    "/api/v1/optimization-runs",
                    json={"forecast_run_id": run_id, "scenario_level": "low", "seed": 42 + idx},
                ).status_code

            with ThreadPoolExecutor(max_workers=4) as pool:
                peak_statuses = list(pool.map(_hit_peaks, [250000.0 + i * 1000 for i in range(6)]))
                opt_statuses = list(pool.map(_hit_opt, range(4)))

            assert all(s == 200 for s in peak_statuses)
            assert all(s == 201 for s in opt_statuses)
    finally:
        db_engine.dispose()


@pytest.mark.unit
def test_validate_cleaned_artifacts_catches_all_corrupt_states() -> None:
    """Cover every quality failure guard in gridsmart.processing.validation."""
    idx = pd.date_range("2014-01-01 00:00:00", periods=4, freq="15min")
    df_ok = pd.DataFrame({"C1": [10.0, 12.0, 11.0, 13.0]}, index=idx)
    snap = QualitySnapshot(
        row_count=4,
        customer_count=1,
        missing_timestamp_count=0,
        duplicate_timestamp_count=0,
        missing_value_count=0,
        negative_value_count=0,
        infinite_value_count=0,
        zero_value_count=0,
        total_load_mean_kw=11.5,
        total_load_max_kw=13.0,
    )
    rec_ok = ReconciliationSummary(
        raw_rows_total=4,
        raw_customers_total=1,
        selected_customers_count=1,
        excluded_customers_count=0,
        pre_window_excluded_rows=0,
        post_window_excluded_rows=0,
        invalid_timestamp_rows_quarantined=0,
        duplicate_rows_removed=0,
        quarantined_unimputable_rows=0,
        accepted_existing_rows=4,
        reindexed_missing_rows_added=0,
        final_accepted_rows=4,
        total_target_cells=4,
        corrected_cells_count=0,
        imputed_cells_count=0,
        dst_adjusted_cells_count=0,
        flagged_spike_cells_count=0,
        unchanged_valid_cells_count=4,
    )

    def _art(frame: pd.DataFrame, cols: list[str], rec: ReconciliationSummary) -> CleaningArtifacts:
        return CleaningArtifacts(
            cleaned_df=frame,
            customer_columns=cols,
            rejected_df=pd.DataFrame(),
            operations_df=pd.DataFrame(),
            before_snapshot=snap,
            after_snapshot=snap,
            reconciliation=rec,
            spike_thresholds={},
        )

    validate_cleaned_artifacts(_art(df_ok, ["C1"], rec_ok))

    # Empty df
    with pytest.raises(DataValidationError, match="empty"):
        validate_cleaned_artifacts(_art(pd.DataFrame(), ["C1"], rec_ok))

    # Non-DatetimeIndex
    with pytest.raises(DataValidationError, match="DatetimeIndex"):
        validate_cleaned_artifacts(_art(df_ok.reset_index(drop=True), ["C1"], rec_ok))

    # NaT index
    nat_df = pd.DataFrame({"C1": [1.0, 2.0]}, index=pd.DatetimeIndex(["2014-01-01", pd.NaT]))
    with pytest.raises(DataValidationError, match="NaT"):
        validate_cleaned_artifacts(_art(nat_df, ["C1"], rec_ok))

    # Non-monotonic timestamps
    unsorted = pd.DataFrame(
        {"C1": [1.0, 2.0]}, index=pd.DatetimeIndex(["2014-01-01 00:15", "2014-01-01 00:00"])
    )
    with pytest.raises(DataValidationError, match="monotonically"):
        validate_cleaned_artifacts(_art(unsorted, ["C1"], rec_ok))

    # Duplicate timestamps
    dup_df = pd.DataFrame(
        {"C1": [1.0, 2.0]}, index=pd.DatetimeIndex(["2014-01-01 00:00", "2014-01-01 00:00"])
    )
    with pytest.raises(DataValidationError, match="duplicate"):
        validate_cleaned_artifacts(_art(dup_df, ["C1"], rec_ok))

    # Missing gap
    gap_df = pd.DataFrame(
        {"C1": [1.0, 2.0]}, index=pd.DatetimeIndex(["2014-01-01 00:00", "2014-01-01 00:30"])
    )
    with pytest.raises(DataValidationError, match="missing timestamps"):
        validate_cleaned_artifacts(_art(gap_df, ["C1"], rec_ok))

    # Missing customer col
    with pytest.raises(DataValidationError, match="Missing expected customer"):
        validate_cleaned_artifacts(_art(df_ok, ["C_MISSING"], rec_ok))

    # NaN / Inf / Negative values
    for bad_val, pat in ((np.nan, "NaN"), (np.inf, "infinite"), (-1.0, "negative")):
        bad_df = df_ok.copy()
        bad_df.iloc[0, 0] = bad_val
        with pytest.raises(DataValidationError, match=pat):
            validate_cleaned_artifacts(_art(bad_df, ["C1"], rec_ok))

    # Reconciliation mismatch
    bad_rec = rec_ok.model_copy(update={"final_accepted_rows": 99})
    with pytest.raises(DataValidationError, match="Accepted row count"):
        validate_cleaned_artifacts(_art(df_ok, ["C1"], bad_rec))

    bad_cust_rec = rec_ok.model_copy(update={"raw_customers_total": 5})
    with pytest.raises(DataValidationError, match="Customer reconciliation mismatch"):
        validate_cleaned_artifacts(_art(df_ok, ["C1"], bad_cust_rec))


@pytest.mark.unit
def test_pipeline_contract_branches_and_repository_error_paths(tmp_path: Path) -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValueError, match="overall_status='failed'"):
        PipelineExecutionReport(
            execution_id="exec-bad-2",
            mode="online_replay",
            overall_status="failed",
            steps=[
                PipelineStepResult(
                    step_name="ok",
                    status="completed",
                    attempts=1,
                    duration_seconds=0.01,
                    started_at_utc=now,
                    finished_at_utc=now,
                )
            ],
            started_at_utc=now,
            finished_at_utc=now,
        )

    mw_schema = FeatureSchema(
        schema_version="1.0",
        dataset_id="ds_1",
        feature_version="1.0.0",
        timestamp_column="timestamp_start",
        target_column="avg_power_kw",
        target_unit="MW",
        max_lookback_hours=168,
        feature_names=["hour_of_day"],
        features=[],
    )
    with pytest.raises(DataValidationError, match="Incompatible target unit"):
        validate_feature_model_compatibility(
            mw_schema, {"selected_trial_id": "m1", "held_out_test_used_for_selection": False}
        )

    kw_schema = mw_schema.model_copy(update={"target_unit": "kW"})
    with pytest.raises(DataValidationError, match="held_out_test_used_for_selection"):
        validate_feature_model_compatibility(
            kw_schema, {"selected_trial_id": "m1", "held_out_test_used_for_selection": True}
        )

    origin = datetime(2014, 8, 1, 0, 0, 0)
    pts = [
        ForecastPoint(
            horizon_step=i + 1,
            timestamp_start=origin + timedelta(hours=i),
            predicted_kw=1000.0,
            predicted_kwh=1000.0,
        )
        for i in range(24)
    ]
    fc = ForecastResponse(
        run_id="r1",
        dataset_id="ds_1",
        model_version="m1",
        model_family="xgb",
        forecast_strategy="recursive",
        feature_version="1.0.0",
        execution_mode="historical_replay",
        forecast_origin=origin,
        horizon_hours=24,
        history_start=origin - timedelta(hours=168),
        history_end=origin - timedelta(hours=1),
        history_rows_used=168,
        uncertainty_method="none",
        summary_peak_kw=1000.0,
        summary_total_kwh=24000.0,
        predictions=pts,
    )
    scen = generate_simulated_devices(
        fc, load_device_settings(), scenario_level="low", seed_override=1
    )
    bad_bg_scen = scen.model_copy(update={"background_demand_kw": [9999.0] * 24})
    with pytest.raises(DataValidationError, match="background demand"):
        validate_scenario_compatibility(fc, bad_bg_scen)

    opt = optimize_peak_load(scen, load_optimization_settings())
    bad_opt = opt.model_copy(update={"flexible_energy_preserved": False})
    with pytest.raises(DataValidationError, match="energy conservation"):
        validate_optimization_traceability(fc, scen, bad_opt)

    opt2 = opt.model_copy(update={"optimized_peak_kw": (opt.optimized_peak_kw or 0.0) + 10.0})
    cmp_res = compare_optimization_scenarios(opt, opt2)
    assert cmp_res["both_valid"] is True
    assert cmp_res["peak_delta_kw"] == pytest.approx(-10.0)

    # Repository ping/list failure against uninitialized file DB
    bad_repo = GridSmartRepository(create_engine("sqlite:///" + str(tmp_path / "missing.sqlite")))
    with pytest.raises(DatabaseConnectionError):
        bad_repo.list_datasets(limit=10, offset=0)
    with pytest.raises(DatabaseConnectionError):
        bad_repo.query_history(
            dataset_id="x", start_timestamp=None, end_timestamp=None, limit=10, offset=0
        )
    bad_repo.engine.dispose()
