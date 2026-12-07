"""Database repository layer cleanly separating SQL access from routes and services."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, delete, func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.schemas import DatasetSummary, DeviceResponse, HistoryPoint
from gridsmart.db_models import (
    SCHEMA_NAME,
    ApiDeviceRecord,
    DatasetRecord,
    ForecastRunRecord,
    HourlyEnergyReading,
    OptimizationRunRecord,
)
from gridsmart.exceptions import DatabaseConnectionError
from gridsmart.optimization.device_schemas import DeviceType


class GridSmartRepository:
    """Repository executing explicit transactions against PostgreSQL or SQLite."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _exec_engine(self) -> Engine:
        if self.engine.dialect.name == "sqlite":
            return self.engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
        return self.engine

    def ping(self) -> None:
        """Verify active DB connection with lightweight query."""
        try:
            with self._exec_engine().connect() as conn:
                conn.execute(text("SELECT 1")).scalar_one()
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Database readiness ping failed: {exc}") from exc

    def list_datasets(self, *, limit: int, offset: int) -> tuple[int, list[DatasetSummary]]:
        try:
            with self._exec_engine().connect() as conn:
                total = int(
                    conn.execute(select(func.count()).select_from(DatasetRecord)).scalar_one()
                )
                rows = (
                    conn.execute(
                        select(DatasetRecord)
                        .order_by(DatasetRecord.created_at_utc.desc(), DatasetRecord.dataset_id)
                        .limit(limit)
                        .offset(offset)
                    )
                    .mappings()
                    .all()
                )
            items = [
                DatasetSummary(
                    dataset_id=str(r["dataset_id"]),
                    dataset_name=str(r["dataset_name"]),
                    source_name=str(r["source_name"]),
                    timezone=str(r["timezone"]),
                    timestamp_convention=str(r["timestamp_convention"]),
                    power_unit=str(r["power_unit"]),
                    energy_unit=str(r["energy_unit"]),
                    resolution_minutes=int(r["resolution_minutes"]),
                    customer_count=int(r["customer_count"]),
                    start_timestamp=r["start_timestamp"],
                    end_timestamp=r["end_timestamp"],
                    row_count=int(r["row_count"]),
                    is_simulated_community=bool(r["is_simulated_community"]),
                )
                for r in rows
            ]
            return total, items
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to list datasets: {exc}") from exc

    def dataset_exists(self, dataset_id: str) -> bool:
        try:
            with self._exec_engine().connect() as conn:
                found = conn.execute(
                    select(DatasetRecord.dataset_id).where(DatasetRecord.dataset_id == dataset_id)
                ).first()
                return found is not None
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to check dataset {dataset_id}: {exc}") from exc

    def query_history(
        self,
        *,
        dataset_id: str,
        start_timestamp: datetime | None,
        end_timestamp: datetime | None,
        limit: int,
        offset: int,
    ) -> tuple[int, list[HistoryPoint]]:
        filters = [HourlyEnergyReading.dataset_id == dataset_id]
        if start_timestamp is not None:
            filters.append(HourlyEnergyReading.timestamp_start >= start_timestamp)
        if end_timestamp is not None:
            filters.append(HourlyEnergyReading.timestamp_start <= end_timestamp)

        where_clause = and_(*filters)
        try:
            with self._exec_engine().connect() as conn:
                total = int(
                    conn.execute(
                        select(func.count()).select_from(HourlyEnergyReading).where(where_clause)
                    ).scalar_one()
                )
                rows = (
                    conn.execute(
                        select(HourlyEnergyReading)
                        .where(where_clause)
                        .order_by(HourlyEnergyReading.timestamp_start.asc())
                        .limit(limit)
                        .offset(offset)
                    )
                    .mappings()
                    .all()
                )
            items = [
                HistoryPoint(
                    dataset_id=str(r["dataset_id"]),
                    timestamp_start=r["timestamp_start"],
                    avg_power_kw=float(r["avg_power_kw"]),
                    energy_kwh=float(r["energy_kwh"]),
                    peak_15min_kw=float(r["peak_15min_kw"]),
                    min_15min_kw=float(r["min_15min_kw"]),
                    completeness_ratio=float(r["completeness_ratio"]),
                    is_complete_hour=bool(r["is_complete_hour"]),
                    is_simulated_aggregate=bool(r["is_simulated_aggregate"]),
                )
                for r in rows
            ]
            return total, items
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to query history: {exc}") from exc

    def fetch_lookback_window(
        self,
        *,
        dataset_id: str,
        forecast_origin: datetime,
        lookback_hours: int,
    ) -> list[dict[str, Any]]:
        """Fetch strictly historical rows prior to forecast_origin."""
        try:
            with self._exec_engine().connect() as conn:
                rows = (
                    conn.execute(
                        select(HourlyEnergyReading)
                        .where(
                            and_(
                                HourlyEnergyReading.dataset_id == dataset_id,
                                HourlyEnergyReading.timestamp_start < forecast_origin,
                            )
                        )
                        .order_by(HourlyEnergyReading.timestamp_start.desc())
                        .limit(lookback_hours)
                    )
                    .mappings()
                    .all()
                )
            ordered = list(reversed(rows))
            return [
                {
                    "timestamp_start": r["timestamp_start"],
                    "avg_power_kw": float(r["avg_power_kw"]),
                    "is_complete_hour": int(bool(r["is_complete_hour"])),
                    "completeness_ratio": float(r["completeness_ratio"]),
                    "imputed_cell_count": int(r["imputed_cell_count"]),
                    "dst_adjusted_intervals": int(r["dst_adjusted_intervals"]),
                }
                for r in ordered
            ]
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to fetch lookback window: {exc}") from exc

    def find_forecast_run_by_origin(
        self,
        *,
        dataset_id: str,
        model_version: str,
        forecast_origin: datetime,
        execution_mode: str,
    ) -> str | None:
        try:
            with self._exec_engine().connect() as conn:
                return (
                    conn.execute(
                        select(ForecastRunRecord.run_id).where(
                            and_(
                                ForecastRunRecord.dataset_id == dataset_id,
                                ForecastRunRecord.model_version == model_version,
                                ForecastRunRecord.forecast_origin == forecast_origin,
                                ForecastRunRecord.execution_mode == execution_mode,
                            )
                        )
                    )
                    .scalars()
                    .first()
                )
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to check existing forecast run: {exc}") from exc

    def _to_device_response(self, rec: Any) -> DeviceResponse:
        dev_type: DeviceType = rec["device_type"]
        return DeviceResponse(
            device_id=str(rec["device_id"]),
            dataset_id=str(rec["dataset_id"]),
            device_type=dev_type,
            rated_power_kw=float(rec["rated_power_kw"]),
            required_energy_kwh=float(rec["required_energy_kwh"]),
            required_duration_hours=int(rec["required_duration_hours"]),
            earliest_step=int(rec["earliest_step"]),
            deadline_step=int(rec["deadline_step"]),
            allowed_intervals=json.loads(str(rec["allowed_intervals_json"])),
            interruptible=bool(rec["interruptible"]),
            is_overnight_window=bool(rec["is_overnight_window"]),
            original_schedule=json.loads(str(rec["original_schedule_json"])),
            enabled=bool(rec["enabled"]),
            is_simulated=bool(rec["is_simulated"]),
            created_at_utc=rec["created_at_utc"],
            updated_at_utc=rec["updated_at_utc"],
        )

    def list_devices(
        self,
        *,
        dataset_id: str | None,
        device_type: str | None,
        enabled: bool | None,
        limit: int,
        offset: int,
    ) -> tuple[int, list[DeviceResponse]]:
        filters = []
        if dataset_id is not None:
            filters.append(ApiDeviceRecord.dataset_id == dataset_id)
        if device_type is not None:
            filters.append(ApiDeviceRecord.device_type == device_type)
        if enabled is not None:
            filters.append(ApiDeviceRecord.enabled == enabled)

        stmt_cnt = select(func.count()).select_from(ApiDeviceRecord)
        stmt_rows = select(ApiDeviceRecord)
        if filters:
            clause = and_(*filters)
            stmt_cnt = stmt_cnt.where(clause)
            stmt_rows = stmt_rows.where(clause)

        try:
            with self._exec_engine().connect() as conn:
                total = int(conn.execute(stmt_cnt).scalar_one())
                rows = (
                    conn.execute(
                        stmt_rows.order_by(ApiDeviceRecord.device_id.asc())
                        .limit(limit)
                        .offset(offset)
                    )
                    .mappings()
                    .all()
                )
            return total, [self._to_device_response(r) for r in rows]
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to list devices: {exc}") from exc

    def get_device(self, device_id: str) -> DeviceResponse | None:
        try:
            with self._exec_engine().connect() as conn:
                rec = (
                    conn.execute(
                        select(ApiDeviceRecord).where(ApiDeviceRecord.device_id == device_id)
                    )
                    .mappings()
                    .first()
                )
            return self._to_device_response(rec) if rec is not None else None
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to fetch device {device_id}: {exc}") from exc

    def create_device(self, payload: dict[str, Any]) -> DeviceResponse:
        now_utc = datetime.now(UTC)
        row = {**payload, "created_at_utc": now_utc, "updated_at_utc": now_utc}
        try:
            with self._exec_engine().begin() as conn:
                conn.execute(insert(ApiDeviceRecord).values(row))
            created = self.get_device(str(payload["device_id"]))
            if created is None:
                raise DatabaseConnectionError("Device vanished after insert")
            return created
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to create device: {exc}") from exc

    def update_device(self, device_id: str, updates: dict[str, Any]) -> DeviceResponse | None:
        vals = {**updates, "updated_at_utc": datetime.now(UTC)}
        try:
            with self._exec_engine().begin() as conn:
                res = conn.execute(
                    update(ApiDeviceRecord)
                    .where(ApiDeviceRecord.device_id == device_id)
                    .values(vals)
                )
                if not res.rowcount:
                    return None
            return self.get_device(device_id)
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to update device {device_id}: {exc}") from exc

    def delete_device(self, device_id: str) -> bool:
        try:
            with self._exec_engine().begin() as conn:
                res = conn.execute(
                    delete(ApiDeviceRecord).where(ApiDeviceRecord.device_id == device_id)
                )
                return bool(res.rowcount and res.rowcount > 0)
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to delete device {device_id}: {exc}") from exc

    def count_optimization_runs(self) -> int:
        try:
            with self._exec_engine().connect() as conn:
                return int(
                    conn.execute(
                        select(func.count()).select_from(OptimizationRunRecord)
                    ).scalar_one()
                )
        except SQLAlchemyError as exc:
            raise DatabaseConnectionError(f"Failed to count optimization runs: {exc}") from exc
