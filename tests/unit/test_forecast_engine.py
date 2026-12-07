"""Automated unit, parity, guardrail, and DB tests for Module 09 24h forecasting engine."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from scripts.run_forecast import main as forecast_cli_main
from sklearn.linear_model import LinearRegression
from sqlalchemy import create_engine, event, func, select

from gridsmart.db_models import (
    SCHEMA_NAME,
    Base,
    DatasetRecord,
    ForecastPointRecord,
    ForecastRunRecord,
)
from gridsmart.exceptions import ConfigurationError, DatabaseConnectionError, DataValidationError
from gridsmart.features.builder import build_feature_dataframe, split_chronological
from gridsmart.features.config import load_feature_settings
from gridsmart.forecasting.db_store import fetch_forecast_run, save_forecast_response
from gridsmart.forecasting.direct import (
    DirectMultiHorizonXGBModel,
    walk_forward_direct_24h_forecast,
)
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.engine_config import EngineSettings, load_engine_settings
from gridsmart.forecasting.evaluator import (
    extract_complete_daily_origins,
    walk_forward_24h_forecast,
)
from gridsmart.forecasting.models import SklearnPipelineModel
from gridsmart.forecasting.schemas import ForecastRequest, HistoricalHourlyPoint


def _make_synthetic_hourly_df(hours: int = 24 * 25) -> pd.DataFrame:
    ts = pd.date_range("2014-01-01 00:00:00", periods=hours, freq="1h")
    hour = ts.hour.to_numpy(dtype=np.float64)
    dow = ts.dayofweek.to_numpy(dtype=np.float64)
    trend = np.linspace(0.0, 20.0, hours)
    load = 120.0 + 35.0 * np.sin(2.0 * np.pi * hour / 24.0 - 0.5) + 8.0 * (dow < 5) + trend
    return pd.DataFrame(
        {
            "timestamp_start": ts,
            "avg_power_kw": load,
            "is_complete_hour": np.ones(hours, dtype=np.int32),
            "completeness_ratio": np.ones(hours, dtype=np.float64),
            "imputed_cell_count": np.zeros(hours, dtype=np.int32),
            "dst_adjusted_intervals": np.zeros(hours, dtype=np.int32),
        }
    )


@dataclass
class _StubConstantModel:
    model_name: str
    value: float

    def fit(self, features: pd.DataFrame, target: pd.Series) -> _StubConstantModel:
        return self

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        return np.full(len(features), self.value, dtype=np.float64)


def _write_synthetic_bundle(
    tmp_path: Path,
    *,
    model_obj: object,
    trial_id: str,
    model_family: str,
    forecast_mode: str,
    schema_json: str,
) -> EngineSettings:
    m_dir = tmp_path / "m08"
    m_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model_obj, m_dir / "final_model.joblib")
    (m_dir / "frozen_selection.json").write_text(
        json.dumps(
            {
                "selected_trial_id": trial_id,
                "selected_model_family": model_family,
                "forecast_mode": forecast_mode,
            }
        ),
        encoding="utf-8",
    )
    schema_path = tmp_path / "feature_schema.json"
    schema_path.write_text(schema_json, encoding="utf-8")

    cfg = EngineSettings()
    cfg.model.model_dir = m_dir
    cfg.model.feature_schema_json = schema_path
    cfg.model.feature_config_yaml = Path("configs/features.yaml")
    cfg.outputs.log_file = tmp_path / "logs" / "engine.jsonl"
    return cfg


@pytest.mark.unit
def test_load_engine_settings_and_missing_file(tmp_path: Path) -> None:
    cfg = load_engine_settings(Path("configs/engine.yaml"))
    assert cfg.forecasting.horizon_hours == 24
    assert cfg.forecasting.out_of_bounds_policy == "raise"
    assert cfg.forecasting.allow_uncertainty_intervals is False

    with pytest.raises(ConfigurationError):
        load_engine_settings(tmp_path / "missing_engine.yaml")


@pytest.mark.unit
def test_engine_matches_offline_recursive_and_prevents_leakage(tmp_path: Path) -> None:
    feat_cfg = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 25)
    feat_df, schema, _ = build_feature_dataframe(hourly_df, feat_cfg)
    train_df, val_df, _ = split_chronological(
        feat_df, feat_cfg.split, timestamp_col=schema.timestamp_column
    )
    origin = extract_complete_daily_origins(val_df)[0]

    model = SklearnPipelineModel(model_name="lin_test", estimator=LinearRegression()).fit(
        train_df[schema.feature_names], train_df[schema.target_column]
    )
    offline_df = walk_forward_24h_forecast(
        model,
        history_df=hourly_df,
        forecast_origins=[origin],
        feature_settings=feat_cfg,
        feature_schema=schema,
        horizon_hours=24,
    )

    cfg = _write_synthetic_bundle(
        tmp_path,
        model_obj=model,
        trial_id="lin_test",
        model_family="linear_regression",
        forecast_mode="recursive",
        schema_json=schema.model_dump_json(indent=2),
    )
    engine = ForecastingEngine.from_settings(cfg)
    resp1 = engine.predict_from_dataframe(hourly_df, forecast_origin=origin)

    # Mutate all future actuals >= origin -> must produce exact same forecast and run_id
    mutated = hourly_df.copy()
    mask = pd.to_datetime(mutated["timestamp_start"]) >= origin
    mutated.loc[mask, "avg_power_kw"] = mutated.loc[mask, "avg_power_kw"] * 9.0 + 500.0
    resp2 = engine.predict_from_dataframe(mutated, forecast_origin=origin)

    assert len(resp1.predictions) == 24
    assert resp1.run_id == resp2.run_id
    assert resp1.model_version == "lin_test"
    assert resp1.forecast_strategy == "recursive"
    assert resp1.uncertainty_method == "not_included_no_validated_intervals"

    online_preds = np.array([p.predicted_kw for p in resp1.predictions])
    mutated_preds = np.array([p.predicted_kw for p in resp2.predictions])
    assert np.array_equal(online_preds, mutated_preds)
    assert np.allclose(online_preds, offline_df["predicted_kw"].to_numpy(), atol=1e-12, rtol=0.0)


@pytest.mark.unit
def test_engine_direct_strategy_parity(tmp_path: Path) -> None:
    feat_cfg = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 25)
    feat_df, schema, _ = build_feature_dataframe(hourly_df, feat_cfg)
    train_df, val_df, _ = split_chronological(
        feat_df, feat_cfg.split, timestamp_col=schema.timestamp_column
    )
    origin = extract_complete_daily_origins(val_df)[0]

    direct = DirectMultiHorizonXGBModel(
        model_name="xgb_direct_test", n_estimators=10, max_depth=3, n_jobs=1, random_seed=42
    ).fit_on_split(train_df, feature_settings=feat_cfg, feature_schema=schema)

    offline_df = walk_forward_direct_24h_forecast(
        direct,
        history_df=hourly_df,
        forecast_origins=[origin],
        feature_settings=feat_cfg,
        feature_schema=schema,
        horizon_hours=24,
    )

    cfg = _write_synthetic_bundle(
        tmp_path,
        model_obj=direct,
        trial_id="xgb_direct_test",
        model_family="xgboost_direct",
        forecast_mode="direct_multi_horizon",
        schema_json=schema.model_dump_json(indent=2),
    )
    engine = ForecastingEngine.from_settings(cfg)
    resp = engine.predict_from_dataframe(hourly_df, forecast_origin=origin)

    online_preds = np.array([p.predicted_kw for p in resp.predictions])
    assert np.allclose(online_preds, offline_df["predicted_kw"].to_numpy(), atol=1e-12, rtol=0.0)


@pytest.mark.unit
def test_engine_matches_module_08_real_artifacts() -> None:
    """Verify live engine reproduces Module 08 held-out test predictions identically."""
    model_file = Path("models/module_08/final_model.joblib")
    hourly_file = Path("data/processed/community_load_hourly.parquet")
    preds_file = Path("reports/tuning/test_predictions.csv")
    if not (model_file.exists() and hourly_file.exists() and preds_file.exists()):
        pytest.skip("Real Module 08 artifacts not present")

    engine = ForecastingEngine.from_config()
    hourly_df = pd.read_parquet(hourly_file)
    offline_preds = pd.read_csv(preds_file)
    offline_selected = offline_preds[offline_preds["model_name"] == engine.model_version].copy()
    offline_selected["forecast_origin_ts"] = pd.to_datetime(offline_selected["forecast_origin"])

    for origin_str in ("2014-07-22 00:00:00", "2014-10-15 00:00:00", "2014-12-31 00:00:00"):
        resp = engine.predict_from_dataframe(hourly_df, forecast_origin=origin_str)
        expected_slice = offline_selected[
            offline_selected["forecast_origin_ts"] == pd.Timestamp(origin_str)
        ].sort_values("horizon_step")
        assert len(expected_slice) == 24
        assert len(resp.predictions) == 24
        assert np.allclose(
            [p.predicted_kw for p in resp.predictions],
            expected_slice["predicted_kw"].to_numpy(),
            atol=1e-9,
            rtol=0.0,
        )


@pytest.mark.unit
def test_engine_validation_insufficient_history_and_guardrails(tmp_path: Path) -> None:
    feat_cfg = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 12)
    _, schema, _ = build_feature_dataframe(hourly_df, feat_cfg)
    origin = pd.Timestamp("2014-01-09 00:00:00")

    neg_model = _StubConstantModel(model_name="neg_stub", value=-25.0)
    cfg = _write_synthetic_bundle(
        tmp_path,
        model_obj=neg_model,
        trial_id="neg_stub",
        model_family="stub",
        forecast_mode="recursive",
        schema_json=schema.model_dump_json(indent=2),
    )

    engine_raise = ForecastingEngine.from_settings(cfg)
    # 1. Insufficient history (< 168h)
    with pytest.raises(DataValidationError, match="Insufficient historical readings"):
        engine_raise.predict_from_dataframe(hourly_df.iloc[:100], forecast_origin=origin)

    # 2. Missing hour inside lookback window (191 hours < origin, 1 missing inside 168h window)
    gapped = hourly_df.drop(index=150).reset_index(drop=True)
    with pytest.raises(DataValidationError, match="Missing or misaligned"):
        engine_raise.predict_from_dataframe(gapped, forecast_origin=origin)

    # 3. Physically invalid negative prediction -> raise policy rejects
    with pytest.raises(DataValidationError, match="physically invalid prediction"):
        engine_raise.predict_from_dataframe(hourly_df, forecast_origin=origin)

    # 4. Clip policy clamps negative predictions safely to 0.0
    cfg.forecasting.out_of_bounds_policy = "clip_lower_zero"
    engine_clip = ForecastingEngine.from_settings(cfg)
    resp_clip = engine_clip.predict_from_dataframe(hourly_df, forecast_origin=origin)
    assert all(p.predicted_kw == 0.0 for p in resp_clip.predictions)

    # 5. Non-finite prediction always rejected
    nan_cfg = _write_synthetic_bundle(
        tmp_path / "nan",
        model_obj=_StubConstantModel(model_name="nan_stub", value=float("nan")),
        trial_id="nan_stub",
        model_family="stub",
        forecast_mode="recursive",
        schema_json=schema.model_dump_json(indent=2),
    )
    with pytest.raises(DataValidationError, match="non-finite prediction"):
        ForecastingEngine.from_settings(nan_cfg).predict_from_dataframe(
            hourly_df, forecast_origin=origin
        )

    # 6. Pydantic request rejects negative historical input
    with pytest.raises(ValidationError):
        ForecastRequest(
            forecast_origin=origin.to_pydatetime(),
            historical_readings=[
                HistoricalHourlyPoint(timestamp_start=origin.to_pydatetime(), avg_power_kw=-5.0)
            ],
        )


@pytest.mark.unit
def test_forecast_db_persistence_idempotency_fk_and_alembic(tmp_path: Path) -> None:
    feat_cfg = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 12)
    _, schema, _ = build_feature_dataframe(hourly_df, feat_cfg)
    origin = pd.Timestamp("2014-01-08 00:00:00")

    cfg = _write_synthetic_bundle(
        tmp_path,
        model_obj=_StubConstantModel(model_name="const_ok", value=150.0),
        trial_id="const_ok",
        model_family="stub",
        forecast_mode="recursive",
        schema_json=schema.model_dump_json(indent=2),
    )
    engine = ForecastingEngine.from_settings(cfg)
    req = ForecastRequest(
        forecast_origin=origin.to_pydatetime(),
        historical_readings=[
            HistoricalHourlyPoint(
                timestamp_start=pd.Timestamp(r["timestamp_start"]).to_pydatetime(),
                avg_power_kw=float(r["avg_power_kw"]),
            )
            for _, r in hourly_df.iloc[: 24 * 7].iterrows()
        ],
    )
    resp = engine.predict(req)

    db_engine = create_engine("sqlite:///:memory:")

    @event.listens_for(db_engine, "connect")
    def _enable_sqlite_fk(dbapi_conn: object, _rec: object) -> None:
        cur = dbapi_conn.cursor()  # type: ignore[attr-defined]
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        Base.metadata.create_all(conn)

    # Unknown dataset_id triggers FK error
    with pytest.raises(DatabaseConnectionError, match="Failed to persist forecast run"):
        save_forecast_response(db_engine, resp)

    # Insert parent DatasetRecord
    now_utc = datetime.now(UTC)
    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).begin() as conn:
        conn.execute(
            DatasetRecord.__table__.insert().values(
                dataset_id=resp.dataset_id,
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
                start_timestamp=datetime(2014, 1, 1),
                end_timestamp=datetime(2014, 1, 10),
                row_count=240,
                is_simulated_community=True,
                processed_file_sha256="0" * 64,
                created_at_utc=now_utc,
                updated_at_utc=now_utc,
            )
        )

    # Save twice cleanly (idempotent upsert)
    run1 = save_forecast_response(db_engine, resp)
    run2 = save_forecast_response(db_engine, resp)
    assert run1 == run2 == resp.run_id

    fetched = fetch_forecast_run(db_engine, resp.run_id)
    assert fetched is not None
    assert len(fetched.predictions) == 24
    assert fetched.summary_total_kwh == pytest.approx(24 * 150.0)

    with db_engine.execution_options(schema_translate_map={SCHEMA_NAME: None}).connect() as conn:
        run_count = conn.execute(select(func.count()).select_from(ForecastRunRecord)).scalar_one()
        pt_count = conn.execute(select(func.count()).select_from(ForecastPointRecord)).scalar_one()
        assert run_count == 1
        assert pt_count == 24
    db_engine.dispose()

    # Verify Alembic 0002 migration compiles cleanly in offline SQL mode
    sql_buf = io.StringIO()
    al_cfg = Config("alembic.ini")
    al_cfg.output_buffer = sql_buf
    command.upgrade(al_cfg, "head", sql=True)
    ddl = sql_buf.getvalue()
    assert "CREATE TABLE gridsmart.forecast_runs" in ddl
    assert "CREATE TABLE gridsmart.forecast_points" in ddl


@pytest.mark.unit
def test_forecast_cli_execution_and_missing_config(tmp_path: Path) -> None:
    assert forecast_cli_main(["--config", str(tmp_path / "missing.yaml")]) == 1

    feat_cfg = load_feature_settings(Path("configs/features.yaml"))
    hourly_df = _make_synthetic_hourly_df(hours=24 * 10)
    _, schema, _ = build_feature_dataframe(hourly_df, feat_cfg)

    cfg = _write_synthetic_bundle(
        tmp_path,
        model_obj=_StubConstantModel(model_name="cli_stub", value=200.0),
        trial_id="cli_stub",
        model_family="stub",
        forecast_mode="recursive",
        schema_json=schema.model_dump_json(indent=2),
    )
    cfg_path = tmp_path / "engine.yaml"
    h_path = tmp_path / "hourly.parquet"
    out_json = tmp_path / "out" / "forecast.json"
    hourly_df.to_parquet(h_path, index=False)

    cfg_path.write_text(
        f"""
model:
  model_dir: "{cfg.model.model_dir.as_posix()}"
  feature_schema_json: "{cfg.model.feature_schema_json.as_posix()}"
  feature_config_yaml: "configs/features.yaml"
data:
  default_hourly_parquet: "{h_path.as_posix()}"
  dataset_id: "synth_v1"
outputs:
  examples_dir: "{(tmp_path / "ex").as_posix()}"
  log_file: "{(tmp_path / "logs" / "eng.jsonl").as_posix()}"
""".strip(),
        encoding="utf-8",
    )

    rc = forecast_cli_main(
        [
            "--config",
            str(cfg_path),
            "--origin",
            "2014-01-08 00:00:00",
            "--output-json",
            str(out_json),
        ]
    )
    assert rc == 0
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["execution_mode"] == "historical_replay"
    assert len(payload["predictions"]) == 24
    assert payload["summary_total_kwh"] == pytest.approx(4800.0)
