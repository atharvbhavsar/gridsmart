"""Transactional PostgreSQL / SQLite persistence for Module 12 MILP optimization runs."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from gridsmart.db_models import SCHEMA_NAME, OptimizationRunRecord
from gridsmart.exceptions import DatabaseConnectionError
from gridsmart.logging import get_logger
from gridsmart.optimization.milp_schemas import OptimizationResult

logger = get_logger("optimization.store")


def _dialect_insert(conn: Connection, table: Any) -> Any:
    if conn.dialect.name == "postgresql":
        return pg_insert(table)
    if conn.dialect.name == "sqlite":
        return sqlite_insert(table)
    raise DatabaseConnectionError(f"Unsupported database dialect: {conn.dialect.name}")


def save_optimization_run(engine: Engine, result: OptimizationResult) -> str:
    """Atomically and idempotently persist MILP optimization results and diagnostics."""
    now_utc = datetime.now(UTC)
    row = {
        "optimization_id": result.optimization_id,
        "scenario_id": result.scenario_id,
        "run_id": result.run_id,
        "dataset_id": result.dataset_id,
        "solver_name": result.diagnostics.solver_name,
        "status": result.status,
        "is_valid_schedule": result.is_valid_schedule,
        "original_peak_kw": result.original_peak_kw,
        "optimized_peak_kw": result.optimized_peak_kw,
        "peak_reduction_kw": result.peak_reduction_kw,
        "peak_reduction_pct": result.peak_reduction_pct,
        "solve_time_seconds": result.diagnostics.solve_time_seconds,
        "flexible_energy_preserved": result.flexible_energy_preserved,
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
            ins = _dialect_insert(conn, OptimizationRunRecord)
            stmt = ins.values(row).on_conflict_do_update(
                index_elements=["optimization_id"],
                set_={
                    "status": ins.excluded.status,
                    "is_valid_schedule": ins.excluded.is_valid_schedule,
                    "optimized_peak_kw": ins.excluded.optimized_peak_kw,
                    "peak_reduction_kw": ins.excluded.peak_reduction_kw,
                    "peak_reduction_pct": ins.excluded.peak_reduction_pct,
                    "solve_time_seconds": ins.excluded.solve_time_seconds,
                    "result_payload_json": ins.excluded.result_payload_json,
                    "created_at_utc": ins.excluded.created_at_utc,
                },
            )
            conn.execute(stmt)

        logger.info(
            "optimization_run_persisted",
            extra={
                "optimization_id": result.optimization_id,
                "status": result.status,
                "optimized_peak_kw": result.optimized_peak_kw,
            },
        )
        return result.optimization_id
    except SQLAlchemyError as exc:
        logger.error(
            "optimization_run_persist_failed",
            extra={"optimization_id": result.optimization_id, "error": str(exc)},
        )
        raise DatabaseConnectionError(
            f"Failed to persist optimization run {result.optimization_id}: {exc}"
        ) from exc


def fetch_optimization_run(engine: Engine, optimization_id: str) -> OptimizationResult | None:
    """Retrieve a persisted OptimizationResult by optimization_id."""
    exec_engine = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
        if engine.dialect.name == "sqlite"
        else engine
    )
    try:
        with exec_engine.connect() as conn:
            payload = (
                conn.execute(
                    select(OptimizationRunRecord.result_payload_json).where(
                        OptimizationRunRecord.optimization_id == optimization_id
                    )
                )
                .scalars()
                .first()
            )
        if payload is None:
            return None
        return OptimizationResult.model_validate_json(str(payload))
    except SQLAlchemyError as exc:
        raise DatabaseConnectionError(
            f"Failed to fetch optimization run {optimization_id}: {exc}"
        ) from exc
