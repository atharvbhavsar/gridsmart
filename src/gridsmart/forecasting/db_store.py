"""Transactional PostgreSQL / SQLite persistence for 24-hour forecast runs and points."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from gridsmart.db_models import SCHEMA_NAME, ForecastPointRecord, ForecastRunRecord
from gridsmart.exceptions import DatabaseConnectionError
from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.logging import get_logger

logger = get_logger("forecasting.db_store")


def _dialect_insert(conn: Connection, table: Any) -> Any:
    if conn.dialect.name == "postgresql":
        return pg_insert(table)
    if conn.dialect.name == "sqlite":
        return sqlite_insert(table)
    raise DatabaseConnectionError(f"Unsupported database dialect: {conn.dialect.name}")


def save_forecast_response(engine: Engine, response: ForecastResponse) -> str:
    """Persist a ForecastResponse and its 24 ForecastPoints atomically and idempotently."""
    now_utc = datetime.now(UTC)
    run_row = {
        "run_id": response.run_id,
        "dataset_id": response.dataset_id,
        "model_version": response.model_version,
        "model_family": response.model_family,
        "forecast_strategy": response.forecast_strategy,
        "feature_version": response.feature_version,
        "execution_mode": response.execution_mode,
        "forecast_origin": response.forecast_origin,
        "horizon_hours": response.horizon_hours,
        "history_start": response.history_start,
        "history_end": response.history_end,
        "history_rows_used": response.history_rows_used,
        "total_predicted_kwh": response.summary_total_kwh,
        "peak_predicted_kw": response.summary_peak_kw,
        "uncertainty_method": response.uncertainty_method,
        "created_at_utc": now_utc,
    }
    point_rows = [
        {
            "run_id": response.run_id,
            "horizon_step": pt.horizon_step,
            "target_timestamp": pt.timestamp_start,
            "predicted_kw": pt.predicted_kw,
            "predicted_kwh": pt.predicted_kwh,
            "lower_bound_kw": pt.lower_bound_kw,
            "upper_bound_kw": pt.upper_bound_kw,
        }
        for pt in response.predictions
    ]

    exec_engine = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
        if engine.dialect.name == "sqlite"
        else engine
    )

    try:
        with exec_engine.begin() as conn:
            run_ins = _dialect_insert(conn, ForecastRunRecord)
            run_stmt = run_ins.values(run_row).on_conflict_do_update(
                index_elements=["run_id"],
                set_={
                    "total_predicted_kwh": run_ins.excluded.total_predicted_kwh,
                    "peak_predicted_kw": run_ins.excluded.peak_predicted_kw,
                    "uncertainty_method": run_ins.excluded.uncertainty_method,
                    "created_at_utc": run_ins.excluded.created_at_utc,
                },
            )
            conn.execute(run_stmt)

            pt_ins = _dialect_insert(conn, ForecastPointRecord)
            pt_stmt = pt_ins.values(point_rows).on_conflict_do_update(
                index_elements=["run_id", "horizon_step"],
                set_={
                    "target_timestamp": pt_ins.excluded.target_timestamp,
                    "predicted_kw": pt_ins.excluded.predicted_kw,
                    "predicted_kwh": pt_ins.excluded.predicted_kwh,
                    "lower_bound_kw": pt_ins.excluded.lower_bound_kw,
                    "upper_bound_kw": pt_ins.excluded.upper_bound_kw,
                },
            )
            conn.execute(pt_stmt)

        logger.info(
            "forecast_persisted",
            extra={
                "run_id": response.run_id,
                "dataset_id": response.dataset_id,
                "points_saved": len(point_rows),
            },
        )
        return response.run_id
    except SQLAlchemyError as exc:
        logger.error(
            "forecast_persist_failed", extra={"run_id": response.run_id, "error": str(exc)}
        )
        raise DatabaseConnectionError(
            f"Failed to persist forecast run {response.run_id}: {exc}"
        ) from exc


def fetch_forecast_run(engine: Engine, run_id: str) -> ForecastResponse | None:
    """Retrieve a persisted ForecastResponse and all 24 ordered points from database."""
    exec_engine = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
        if engine.dialect.name == "sqlite"
        else engine
    )
    try:
        with exec_engine.connect() as conn:
            run_row = (
                conn.execute(select(ForecastRunRecord).where(ForecastRunRecord.run_id == run_id))
                .mappings()
                .first()
            )
            if run_row is None:
                return None

            pt_rows = (
                conn.execute(
                    select(ForecastPointRecord)
                    .where(ForecastPointRecord.run_id == run_id)
                    .order_by(ForecastPointRecord.horizon_step.asc())
                )
                .mappings()
                .all()
            )
        points = [
            ForecastPoint(
                horizon_step=int(r["horizon_step"]),
                timestamp_start=r["target_timestamp"],
                predicted_kw=float(r["predicted_kw"]),
                predicted_kwh=float(r["predicted_kwh"]),
                lower_bound_kw=r["lower_bound_kw"],
                upper_bound_kw=r["upper_bound_kw"],
            )
            for r in pt_rows
        ]
        return ForecastResponse(
            run_id=str(run_row["run_id"]),
            dataset_id=str(run_row["dataset_id"]),
            model_version=str(run_row["model_version"]),
            model_family=str(run_row["model_family"]),
            forecast_strategy=str(run_row["forecast_strategy"]),
            feature_version=str(run_row["feature_version"]),
            execution_mode=run_row["execution_mode"],
            forecast_origin=run_row["forecast_origin"],
            horizon_hours=int(run_row["horizon_hours"]),
            history_start=run_row["history_start"],
            history_end=run_row["history_end"],
            history_rows_used=int(run_row["history_rows_used"]),
            uncertainty_method=str(run_row["uncertainty_method"]),
            summary_peak_kw=float(run_row["peak_predicted_kw"]),
            summary_total_kwh=float(run_row["total_predicted_kwh"]),
            predictions=points,
        )
    except SQLAlchemyError as exc:
        raise DatabaseConnectionError(f"Failed to fetch forecast run {run_id}: {exc}") from exc
