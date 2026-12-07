"""Separate database schema & transactional loader for GreenView Residency (Environment B)."""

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

from gridsmart.society.config import DemoSocietySettings

DEMO_SCHEMA = "demo_society"


class SocietyBase(DeclarativeBase):
    """Declarative base for Environment B (demonstration society) tables."""

    metadata = MetaData(schema=DEMO_SCHEMA)


class DemoSocietyRecord(SocietyBase):
    __tablename__ = "societies"
    __table_args__ = {"schema": DEMO_SCHEMA}

    society_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    society_name: Mapped[str] = mapped_column(String(128), nullable=False)
    society_type: Mapped[str] = mapped_column(String(128), nullable=False)
    number_of_buildings: Mapped[int] = mapped_column(Integer, nullable=False)
    number_of_flats: Mapped[int] = mapped_column(Integer, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    configured_grid_capacity_kw: Mapped[float] = mapped_column(Float, nullable=False)
    data_source: Mapped[str] = mapped_column(String(64), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DemoBuildingRecord(SocietyBase):
    __tablename__ = "buildings"
    __table_args__ = {"schema": DEMO_SCHEMA}

    building_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    society_id: Mapped[str] = mapped_column(
        String(64), ForeignKey(f"{DEMO_SCHEMA}.societies.society_id"), nullable=False
    )
    building_name: Mapped[str] = mapped_column(String(64), nullable=False)
    number_of_floors: Mapped[int] = mapped_column(Integer, nullable=False)
    number_of_flats: Mapped[int] = mapped_column(Integer, nullable=False)
    building_type: Mapped[str] = mapped_column(String(64), nullable=False)
    common_area_meter_id: Mapped[str] = mapped_column(String(64), nullable=False)
    configured_capacity_kw: Mapped[float] = mapped_column(Float, nullable=False)


class DemoFlatRecord(SocietyBase):
    __tablename__ = "flats"
    __table_args__ = (
        Index("ix_demo_flats_building", "building_id"),
        {"schema": DEMO_SCHEMA},
    )

    flat_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    society_id: Mapped[str] = mapped_column(
        String(64), ForeignKey(f"{DEMO_SCHEMA}.societies.society_id"), nullable=False
    )
    building_id: Mapped[str] = mapped_column(
        String(64), ForeignKey(f"{DEMO_SCHEMA}.buildings.building_id"), nullable=False
    )
    building_name: Mapped[str] = mapped_column(String(64), nullable=False)
    floor_number: Mapped[int] = mapped_column(Integer, nullable=False)
    flat_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    flat_type: Mapped[str] = mapped_column(String(32), nullable=False)
    floor_area_sqft: Mapped[int] = mapped_column(Integer, nullable=False)
    number_of_occupants: Mapped[int] = mapped_column(Integer, nullable=False)
    occupancy_status: Mapped[str] = mapped_column(String(32), nullable=False)
    meter_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sanctioned_load_kw: Mapped[float] = mapped_column(Float, nullable=False)
    maximum_allowed_load_kw: Mapped[float] = mapped_column(Float, nullable=False)
    flexible_load_participation: Mapped[bool] = mapped_column(Boolean, nullable=False)
    data_source: Mapped[str] = mapped_column(String(64), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DemoResidentRecord(SocietyBase):
    __tablename__ = "residents"
    __table_args__ = {"schema": DEMO_SCHEMA}

    resident_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    flat_id: Mapped[str] = mapped_column(
        String(64), ForeignKey(f"{DEMO_SCHEMA}.flats.flat_id"), nullable=False
    )
    flat_number: Mapped[str] = mapped_column(String(32), nullable=False)
    resident_name: Mapped[str] = mapped_column(String(128), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(32), nullable=False)
    email_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    number_of_family_members: Mapped[int] = mapped_column(Integer, nullable=False)
    preferred_contact_method: Mapped[str] = mapped_column(String(64), nullable=False)
    optimization_consent: Mapped[bool] = mapped_column(Boolean, nullable=False)
    notification_preference: Mapped[str] = mapped_column(String(64), nullable=False)
    data_source: Mapped[str] = mapped_column(String(64), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DemoApplianceRecord(SocietyBase):
    __tablename__ = "appliances"
    __table_args__ = (
        Index("ix_demo_appliances_flat", "flat_id"),
        {"schema": DEMO_SCHEMA},
    )

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    flat_id: Mapped[str] = mapped_column(
        String(64), ForeignKey(f"{DEMO_SCHEMA}.flats.flat_id"), nullable=False
    )
    flat_number: Mapped[str] = mapped_column(String(32), nullable=False)
    device_name: Mapped[str] = mapped_column(String(64), nullable=False)
    device_category: Mapped[str] = mapped_column(String(64), nullable=False)
    device_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    rated_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    typical_operating_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    typical_operating_duration_hours: Mapped[float] = mapped_column(Float, nullable=False)
    required_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    is_flexible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_interruptible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    optimization_consent: Mapped[bool] = mapped_column(Boolean, nullable=False)
    device_status: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DemoHourlySocietyConsumption(SocietyBase):
    __tablename__ = "hourly_society_consumption"
    __table_args__ = {"schema": DEMO_SCHEMA}

    timestamp_start: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    flats_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    common_area_kw: Mapped[float] = mapped_column(Float, nullable=False)
    total_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    total_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)


class DemoHourlyBuildingConsumption(SocietyBase):
    __tablename__ = "hourly_building_consumption"
    __table_args__ = {"schema": DEMO_SCHEMA}

    timestamp_start: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    building_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    flats_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    common_area_kw: Mapped[float] = mapped_column(Float, nullable=False)
    total_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    total_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)


class DemoOptimizationRunRecord(SocietyBase):
    __tablename__ = "optimization_runs"
    __table_args__ = {"schema": DEMO_SCHEMA}

    optimization_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    forecast_date: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    original_peak_kw: Mapped[float] = mapped_column(Float, nullable=False)
    optimized_peak_kw: Mapped[float] = mapped_column(Float, nullable=False)
    original_cost_inr: Mapped[float] = mapped_column(Float, nullable=False)
    optimized_cost_inr: Mapped[float] = mapped_column(Float, nullable=False)
    cost_savings_inr: Mapped[float] = mapped_column(Float, nullable=False)
    rescheduled_devices: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)


def _mapped_engine(engine: Engine) -> Engine:
    if engine.dialect.name == "sqlite":
        return engine.execution_options(schema_translate_map={DEMO_SCHEMA: None})
    return engine


def load_society_processed_to_db(cfg: DemoSocietySettings, engine: Engine) -> dict[str, int]:
    """Transactionally load cleaned GreenView Residency tables into PostgreSQL or SQLite."""
    p_dir = cfg.paths.processed_dir
    m_eng = _mapped_engine(engine)
    SocietyBase.metadata.create_all(m_eng)

    soc_df = pd.read_parquet(p_dir / "society_master.parquet")
    bld_df = pd.read_parquet(p_dir / "buildings_master.parquet")
    flt_df = pd.read_parquet(p_dir / "flats_master.parquet")
    res_df = pd.read_parquet(p_dir / "residents_master.parquet")
    app_df = pd.read_parquet(p_dir / "appliances_master.parquet")
    hsoc_df = pd.read_parquet(p_dir / "hourly_society_consumption.parquet")
    hbld_df = pd.read_parquet(p_dir / "hourly_building_consumption.parquet")

    with m_eng.begin() as conn:
        for tbl in (
            DemoApplianceRecord.__table__,
            DemoResidentRecord.__table__,
            DemoFlatRecord.__table__,
            DemoBuildingRecord.__table__,
            DemoSocietyRecord.__table__,
            DemoHourlyBuildingConsumption.__table__,
            DemoHourlySocietyConsumption.__table__,
        ):
            conn.execute(tbl.delete())

        conn.execute(
            DemoSocietyRecord.__table__.insert(),
            soc_df.rename(columns=str.lower).to_dict(orient="records"),
        )
        conn.execute(
            DemoBuildingRecord.__table__.insert(),
            bld_df.rename(columns=str.lower).to_dict(orient="records"),
        )
        conn.execute(
            DemoFlatRecord.__table__.insert(),
            flt_df.rename(columns=str.lower).to_dict(orient="records"),
        )
        conn.execute(
            DemoResidentRecord.__table__.insert(),
            res_df.rename(columns=str.lower).to_dict(orient="records"),
        )
        app_cols = [
            "device_id",
            "flat_id",
            "flat_number",
            "device_name",
            "device_category",
            "device_quantity",
            "rated_power_kw",
            "typical_operating_power_kw",
            "typical_operating_duration_hours",
            "required_energy_kwh",
            "is_flexible",
            "is_interruptible",
            "optimization_consent",
            "device_status",
            "is_synthetic",
        ]
        conn.execute(
            DemoApplianceRecord.__table__.insert(),
            app_df.rename(columns=str.lower)[app_cols].to_dict(orient="records"),
        )
        conn.execute(
            DemoHourlySocietyConsumption.__table__.insert(),
            hsoc_df[
                [
                    "timestamp_start",
                    "flats_power_kw",
                    "common_area_kw",
                    "total_power_kw",
                    "total_energy_kwh",
                ]
            ].to_dict(orient="records"),
        )
        conn.execute(
            DemoHourlyBuildingConsumption.__table__.insert(),
            hbld_df.rename(columns=str.lower)[
                [
                    "timestamp_start",
                    "building_id",
                    "flats_power_kw",
                    "common_area_kw",
                    "total_power_kw",
                    "total_energy_kwh",
                ]
            ].to_dict(orient="records"),
        )

    return {
        "societies": len(soc_df),
        "buildings": len(bld_df),
        "flats": len(flt_df),
        "residents": len(res_df),
        "appliances": len(app_df),
        "hourly_society": len(hsoc_df),
        "hourly_building": len(hbld_df),
    }


def create_demo_sqlite_engine(db_path: Path = Path(".tmp/demo_society.sqlite")) -> Engine:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(
        f"sqlite:///{db_path.resolve().as_posix()}",
        connect_args={"check_same_thread": False},
    )


def utc_now() -> datetime:
    return datetime.now(UTC)
