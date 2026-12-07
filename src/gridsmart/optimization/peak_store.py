"""Transactional PostgreSQL / SQLite persistence for Module 10 peak analysis reports."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from gridsmart.db_models import SCHEMA_NAME, PeakAnalysisRecord
from gridsmart.exceptions import DatabaseConnectionError
from gridsmart.logging import get_logger
from gridsmart.optimization.peak_schemas import PeakAnalysisResult

logger = get_logger("optimization.peak_store")


def _dialect_insert(conn: Connection, table: Any) -> Any:
    if conn.dialect.name == "postgresql":
        return pg_insert(table)
    if conn.dialect.name == "sqlite":
        return sqlite_insert(table)
    raise DatabaseConnectionError(f"Unsupported database dialect: {conn.dialect.name}")


def save_peak_analysis(engine: Engine, result: PeakAnalysisResult) -> str:
    """Persist PeakAnalysisResult atomically and idempotently linked to forecast_runs."""
    now_utc = datetime.now(UTC)
    row = {
        "analysis_id": result.analysis_id,
        "run_id": result.run_id,
        "dataset_id": result.dataset_id,
        "model_version": result.model_version,
        "forecast_origin": result.forecast_origin,
        "peak_kw": result.peak_kw,
        "min_kw": result.min_kw,
        "average_kw": result.average_kw,
        "total_kwh": result.total_kwh,
        "load_factor": result.load_factor,
        "configured_capacity_kw": result.configured_capacity_kw,
        "is_simulated_capacity": result.is_simulated_capacity,
        "overall_risk_level": result.overall_risk_level,
        "high_risk_hour_count": result.high_risk_hour_count,
        "exceedance_hour_count": result.exceedance_hour_count,
        "peak_period_count": len(result.peak_periods),
        "result_payload_json": result.model_dump_json(),
        "created_at_utc": now_utc,
    }

    exec_engine = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
        if engine.dialect.name == "sqlite"
        else engine
    )

    try:
        with exec_engine.begin() as conn:
            ins = _dialect_insert(conn, PeakAnalysisRecord)
            stmt = ins.values(row).on_conflict_do_update(
                index_elements=["analysis_id"],
                set_={
                    "overall_risk_level": ins.excluded.overall_risk_level,
                    "high_risk_hour_count": ins.excluded.high_risk_hour_count,
                    "exceedance_hour_count": ins.excluded.exceedance_hour_count,
                    "peak_period_count": ins.excluded.peak_period_count,
                    "result_payload_json": ins.excluded.result_payload_json,
                    "created_at_utc": ins.excluded.created_at_utc,
                },
            )
            conn.execute(stmt)

        logger.info(
            "peak_analysis_persisted",
            extra={
                "analysis_id": result.analysis_id,
                "run_id": result.run_id,
                "overall_risk_level": result.overall_risk_level,
            },
        )
        return result.analysis_id
    except SQLAlchemyError as exc:
        logger.error(
            "peak_analysis_persist_failed",
            extra={"analysis_id": result.analysis_id, "error": str(exc)},
        )
        raise DatabaseConnectionError(
            f"Failed to persist peak analysis {result.analysis_id}: {exc}"
        ) from exc


def fetch_peak_analysis(engine: Engine, analysis_id: str) -> PeakAnalysisResult | None:
    """Retrieve a persisted PeakAnalysisResult by analysis_id."""
    exec_engine = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
        if engine.dialect.name == "sqlite"
        else engine
    )
    try:
        with exec_engine.connect() as conn:
            row = (
                conn.execute(
                    select(PeakAnalysisRecord.result_payload_json).where(
                        PeakAnalysisRecord.analysis_id == analysis_id
                    )
                )
                .scalars()
                .first()
            )
        if row is None:
            return None
        return PeakAnalysisResult.model_validate_json(str(row))
    except SQLAlchemyError as exc:
        raise DatabaseConnectionError(
            f"Failed to fetch peak analysis {analysis_id}: {exc}"
        ) from exc
