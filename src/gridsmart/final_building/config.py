"""Configuration loader for GreenView Residency final 200-flat single-building app."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class BuildingSpec(BaseModel):
    building_name: str = "GreenView Residency"
    floors: int = 20
    flats_per_floor: int = 10
    total_flats: int = 200
    timezone: str = "Asia/Kolkata"
    configured_grid_capacity_kw: float = 420.0
    random_seed: int = 20261208
    start_date: str = "2024-01-01"
    end_date: str = "2026-05-31"
    interval_minutes: int = 15
    data_source: str = "synthetic_final_building"


class FinalBuildingPaths(BaseModel):
    root_dir: Path = Path("data/final_building")
    raw_xlsx: Path = Path("data/final_building/raw/GridSmart_Final_Raw_Dataset.xlsx")
    interim_dir: Path = Path("data/final_building/interim")
    cleaned_dir: Path = Path("data/final_building/cleaned")
    processed_dir: Path = Path("data/final_building/processed")
    features_dir: Path = Path("data/final_building/features")
    validation_dir: Path = Path("data/final_building/validation")
    metadata_dir: Path = Path("data/final_building/metadata")
    models_dir: Path = Path("models/final_building")
    reports_dir: Path = Path("reports/final_building")
    testing_reports_dir: Path = Path("reports/testing/final_building")
    verification_report: Path = Path("reports/testing/final_building_verification.md")

    def ensure_dirs(self) -> None:
        self.raw_xlsx.parent.mkdir(parents=True, exist_ok=True)
        for name in (
            "interim_dir",
            "cleaned_dir",
            "processed_dir",
            "features_dir",
            "validation_dir",
            "metadata_dir",
            "models_dir",
            "reports_dir",
            "testing_reports_dir",
        ):
            getattr(self, name).mkdir(parents=True, exist_ok=True)
        self.verification_report.parent.mkdir(parents=True, exist_ok=True)


class EmailSettings(BaseModel):
    allowed_recipients_default: list[str] = Field(
        default_factory=lambda: [
            "atharvbhavsar99@gmail.com",
            "aq593715@gmail.com",
            "bhavsaratharv9@gmail.com",
        ]
    )


class FinalBuildingSettings(BaseModel):
    building: BuildingSpec = Field(default_factory=BuildingSpec)
    paths: FinalBuildingPaths = Field(default_factory=FinalBuildingPaths)
    email: EmailSettings = Field(default_factory=EmailSettings)


def load_final_building_settings(
    config_path: Path = Path("configs/final_building.yaml"),
) -> FinalBuildingSettings:
    if not config_path.exists():
        return FinalBuildingSettings()
    raw: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return FinalBuildingSettings(**raw)
