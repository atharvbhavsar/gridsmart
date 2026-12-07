"""Transactional PostgreSQL / SQLite persistence for Module 11 flexible-load scenarios."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from gridsmart.db_models import SCHEMA_NAME, SimulatedDeviceRecord, SimulationScenarioRecord
from gridsmart.exceptions import DatabaseConnectionError
from gridsmart.logging import get_logger
from gridsmart.optimization.device_schemas import FlexibleLoadScenario

logger = get_logger("optimization.scenario_store")


def _dialect_insert(conn: Connection, table: Any) -> Any:
    if conn.dialect.name == "postgresql":
        return pg_insert(table)
    if conn.dialect.name == "sqlite":
        return sqlite_insert(table)
    raise DatabaseConnectionError(f"Unsupported database dialect: {conn.dialect.name}")


def save_flexible_scenario(engine: Engine, scenario: FlexibleLoadScenario) -> str:
    """Atomically and idempotently persist scenario metadata and simulated device roster."""
    now_utc = datetime.now(UTC)
    scenario_row = {
        "scenario_id": scenario.scenario_id,
        "run_id": scenario.run_id,
        "dataset_id": scenario.dataset_id,
        "scenario_level": scenario.scenario_level,
        "random_seed": scenario.random_seed,
        "device_count": scenario.device_count,
        "enabled_device_count": scenario.enabled_device_count,
        "background_total_kwh": scenario.background_total_kwh,
        "flexible_total_kwh": scenario.flexible_total_kwh,
        "original_total_kwh": scenario.original_total_kwh,
        "original_peak_kw": scenario.original_peak_kw,
        "is_simulated": scenario.is_simulated_devices,
        "scenario_payload_json": scenario.model_dump_json(),
        "created_at_utc": now_utc,
    }
    device_rows = [
        {
            "scenario_id": scenario.scenario_id,
            "device_id": d.device_id,
            "device_type": d.device_type,
            "rated_power_kw": d.rated_power_kw,
            "required_energy_kwh": d.required_energy_kwh,
            "required_duration_hours": d.required_duration_hours,
            "earliest_step": d.earliest_step,
            "deadline_step": d.deadline_step,
            "interruptible": d.interruptible,
            "is_overnight_window": d.is_overnight_window,
            "enabled": d.enabled,
            "is_simulated": d.is_simulated,
            "allowed_intervals_json": json.dumps(d.allowed_intervals),
            "original_schedule_json": json.dumps(d.original_schedule),
        }
        for d in scenario.devices
    ]

    exec_engine = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
        if engine.dialect.name == "sqlite"
        else engine
    )
    try:
        with exec_engine.begin() as conn:
            sc_ins = _dialect_insert(conn, SimulationScenarioRecord)
            sc_stmt = sc_ins.values(scenario_row).on_conflict_do_update(
                index_elements=["scenario_id"],
                set_={
                    "flexible_total_kwh": sc_ins.excluded.flexible_total_kwh,
                    "original_total_kwh": sc_ins.excluded.original_total_kwh,
                    "original_peak_kw": sc_ins.excluded.original_peak_kw,
                    "scenario_payload_json": sc_ins.excluded.scenario_payload_json,
                    "created_at_utc": sc_ins.excluded.created_at_utc,
                },
            )
            conn.execute(sc_stmt)

            dev_ins = _dialect_insert(conn, SimulatedDeviceRecord)
            dev_stmt = dev_ins.values(device_rows).on_conflict_do_update(
                index_elements=["scenario_id", "device_id"],
                set_={
                    "rated_power_kw": dev_ins.excluded.rated_power_kw,
                    "required_energy_kwh": dev_ins.excluded.required_energy_kwh,
                    "allowed_intervals_json": dev_ins.excluded.allowed_intervals_json,
                    "original_schedule_json": dev_ins.excluded.original_schedule_json,
                },
            )
            conn.execute(dev_stmt)

        logger.info(
            "flexible_scenario_persisted",
            extra={
                "scenario_id": scenario.scenario_id,
                "scenario_level": scenario.scenario_level,
                "device_count": len(device_rows),
            },
        )
        return scenario.scenario_id
    except SQLAlchemyError as exc:
        logger.error(
            "flexible_scenario_persist_failed",
            extra={"scenario_id": scenario.scenario_id, "error": str(exc)},
        )
        raise DatabaseConnectionError(
            f"Failed to persist scenario {scenario.scenario_id}: {exc}"
        ) from exc


def fetch_flexible_scenario(engine: Engine, scenario_id: str) -> FlexibleLoadScenario | None:
    """Retrieve a persisted FlexibleLoadScenario by scenario_id."""
    exec_engine = (
        engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
        if engine.dialect.name == "sqlite"
        else engine
    )
    try:
        with exec_engine.connect() as conn:
            payload = (
                conn.execute(
                    select(SimulationScenarioRecord.scenario_payload_json).where(
                        SimulationScenarioRecord.scenario_id == scenario_id
                    )
                )
                .scalars()
                .first()
            )
        if payload is None:
            return None
        return FlexibleLoadScenario.model_validate_json(str(payload))
    except SQLAlchemyError as exc:
        raise DatabaseConnectionError(f"Failed to fetch scenario {scenario_id}: {exc}") from exc
