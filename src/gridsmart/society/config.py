"""Configuration loader for GreenView Residency demonstration society."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class SocietySpec(BaseModel):
    """Configurable residential society topology."""

    society_id: str = "SOC_GREENVIEW_01"
    society_name: str = "GreenView Residency"
    society_type: str = "Residential Apartment Society (Simulated Demo)"
    buildings: list[str] = Field(default_factory=lambda: ["A", "B", "C", "D"])
    floors_per_building: int = 10
    flats_per_floor: int = 5
    timezone: str = "Asia/Kolkata"
    configured_grid_capacity_kw: float = 480.0
    building_capacity_kw: float = 130.0
    random_seed: int = 20261207
    start_date: str = "2024-01-01"
    end_date: str = "2026-05-31"
    interval_minutes: int = 15
    data_source: str = "synthetic_demo_society"


class SocietyPaths(BaseModel):
    """Directory paths for Environment B (demonstration society)."""

    root_dir: Path = Path("data/demo_society")
    raw_dir: Path = Path("data/demo_society/raw")
    master_data_dir: Path = Path("data/demo_society/raw/master_data")
    meter_readings_dir: Path = Path("data/demo_society/raw/meter_readings")
    device_schedules_dir: Path = Path("data/demo_society/raw/device_schedules")
    tariffs_dir: Path = Path("data/demo_society/raw/tariffs")
    interim_dir: Path = Path("data/demo_society/interim")
    processed_dir: Path = Path("data/demo_society/processed")
    features_dir: Path = Path("data/demo_society/features")
    simulation_dir: Path = Path("data/demo_society/simulation")
    validation_dir: Path = Path("data/demo_society/validation")
    metadata_dir: Path = Path("data/demo_society/metadata")
    models_dir: Path = Path("models/demo_society")
    reports_dir: Path = Path("reports/demo_society")
    testing_reports_dir: Path = Path("reports/testing/demo_society")

    def ensure_all_dirs(self) -> None:
        for field_name in type(self).model_fields:
            path = getattr(self, field_name)
            if isinstance(path, Path):
                path.mkdir(parents=True, exist_ok=True)


class TariffBand(BaseModel):
    hours: list[int]
    rate: float
    label: str


class DemoSocietySettings(BaseModel):
    society: SocietySpec = Field(default_factory=SocietySpec)
    paths: SocietyPaths = Field(default_factory=SocietyPaths)
    tariffs_inr_per_kwh: dict[str, TariffBand] = Field(default_factory=dict)


def load_demo_society_settings(
    config_path: Path = Path("configs/demo_society.yaml"),
) -> DemoSocietySettings:
    """Load demonstration society YAML configuration."""
    if not config_path.exists():
        return DemoSocietySettings()
    raw: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return DemoSocietySettings(**raw)
