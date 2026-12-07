"""Database schema (final_building) & transactional loader — cost tables excluded."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    create_engine,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from gridsmart.final_building.config import FinalBuildingSettings

FINAL_SCHEMA = "final_building"


class FinalBase(DeclarativeBase):
    metadata = MetaData(schema=FINAL_SCHEMA)


class FinalFlatRecord(FinalBase):
    __tablename__ = "flats"
    __table_args__ = {"schema": FINAL_SCHEMA}

    flat_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    flat_number: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    building_name: Mapped[str] = mapped_column(String(64), nullable=False)
    floor_number: Mapped[int] = mapped_column(Integer, nullable=False)
    flat_type: Mapped[str] = mapped_column(String(16), nullable=False)
    house_area_sqft: Mapped[int] = mapped_column(Integer, nullable=False)
    carpet_area_sqft: Mapped[int] = mapped_column(Integer, nullable=False)
    number_of_occupants: Mapped[int] = mapped_column(Integer, nullable=False)
    resident_name: Mapped[str] = mapped_column(String(128), nullable=False)
    resident_phone_number: Mapped[str] = mapped_column(String(32), nullable=False)
    resident_email_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    meter_id: Mapped[str] = mapped_column(String(32), nullable=False)
    meter_status: Mapped[str] = mapped_column(String(32), nullable=False)
    sanctioned_load_kw: Mapped[float] = mapped_column(Float, nullable=False)
    maximum_allowed_load_kw: Mapped[float] = mapped_column(Float, nullable=False)
    optimization_consent: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class FinalApplianceRecord(FinalBase):
    __tablename__ = "appliances"
    __table_args__ = (
        Index("ix_final_appliances_flat", "flat_id"),
        {"schema": FINAL_SCHEMA},
    )

    device_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    flat_id: Mapped[str] = mapped_column(
        String(32), ForeignKey(f"{FINAL_SCHEMA}.flats.flat_id"), nullable=False
    )
    flat_number: Mapped[str] = mapped_column(String(16), nullable=False)
    appliance_name: Mapped[str] = mapped_column(String(64), nullable=False)
    appliance_category: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    rated_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    typical_operating_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    typical_daily_operating_hours: Mapped[float] = mapped_column(Float, nullable=False)
    typical_daily_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    is_flexible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_interruptible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    optimization_consent: Mapped[bool] = mapped_column(Boolean, nullable=False)


class FinalHourlyBuildingRecord(FinalBase):
    __tablename__ = "hourly_building_consumption"
    __table_args__ = {"schema": FINAL_SCHEMA}

    timestamp_start: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    total_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    total_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    flat_count: Mapped[int] = mapped_column(Integer, nullable=False)


class EmailDeliveryLog(FinalBase):
    __tablename__ = "email_delivery_logs"
    __table_args__ = {"schema": FINAL_SCHEMA}

    log_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    recipient_email: Mapped[str] = mapped_column(String(128), nullable=False)
    flat_number: Mapped[str] = mapped_column(String(16), nullable=False)
    appliance_name: Mapped[str] = mapped_column(String(64), nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    subject: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def _mapped_engine(engine: Engine) -> Engine:
    if engine.dialect.name == "sqlite":
        return engine.execution_options(schema_translate_map={FINAL_SCHEMA: None})
    return engine


def load_final_processed_to_db(cfg: FinalBuildingSettings, engine: Engine) -> dict[str, int]:
    p_dir = cfg.paths.processed_dir
    m_eng = _mapped_engine(engine)
    FinalBase.metadata.create_all(m_eng)

    flats_df = pd.read_parquet(p_dir / "flats_master.parquet")
    apps_df = pd.read_parquet(p_dir / "appliances_master.parquet")
    hbld_df = pd.read_parquet(p_dir / "hourly_building_consumption.parquet")

    flat_cols = [
        "flat_id",
        "flat_number",
        "building_name",
        "floor_number",
        "flat_type",
        "house_area_sqft",
        "carpet_area_sqft",
        "number_of_occupants",
        "resident_name",
        "resident_phone_number",
        "resident_email_id",
        "meter_id",
        "meter_status",
        "sanctioned_load_kw",
        "maximum_allowed_load_kw",
        "optimization_consent",
        "is_synthetic",
    ]
    app_cols = [
        "device_id",
        "flat_id",
        "flat_number",
        "appliance_name",
        "appliance_category",
        "quantity",
        "rated_power_kw",
        "typical_operating_power_kw",
        "typical_daily_operating_hours",
        "typical_daily_energy_kwh",
        "is_flexible",
        "is_interruptible",
        "optimization_consent",
    ]
    with m_eng.begin() as conn:
        for tbl in (
            FinalApplianceRecord.__table__,
            FinalFlatRecord.__table__,
            FinalHourlyBuildingRecord.__table__,
        ):
            conn.execute(tbl.delete())
        conn.execute(
            FinalFlatRecord.__table__.insert(),
            flats_df.rename(columns=str.lower)[flat_cols].to_dict(orient="records"),
        )
        conn.execute(
            FinalApplianceRecord.__table__.insert(),
            apps_df.rename(columns=str.lower)[app_cols].to_dict(orient="records"),
        )
        conn.execute(
            FinalHourlyBuildingRecord.__table__.insert(),
            hbld_df.to_dict(orient="records"),
        )

    return {
        "flats": len(flats_df),
        "appliances": len(apps_df),
        "hourly_building": len(hbld_df),
    }


def create_final_sqlite_engine(db_path: Path = Path(".tmp/final_building.sqlite")) -> Engine:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(
        f"sqlite:///{db_path.resolve().as_posix()}",
        connect_args={"check_same_thread": False},
    )


def utc_now() -> datetime:
    return datetime.now(UTC)
