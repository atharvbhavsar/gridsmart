"""Configuration loading and validation for Module 05 transformation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_TRANSFORMATION_CONFIG_PATH = Path("configs/transformation.yaml")


class DatasetMetadataConfig(BaseModel):
    """Dataset identity and unit metadata stored in PostgreSQL and reports."""

    dataset_id: str = Field(min_length=1, max_length=64)
    dataset_name: str = Field(min_length=1, max_length=128)
    source_name: str = Field(min_length=1, max_length=255)
    source_url: str = Field(min_length=1)
    timezone: str = Field(default="Europe/Lisbon", min_length=1)
    timestamp_convention: str = Field(default="interval_start_left_closed_left", min_length=1)
    power_unit: Literal["kW"] = "kW"
    energy_unit: Literal["kWh"] = "kWh"


class TransformationInputConfig(BaseModel):
    """Cleaned input dataset and resolution settings."""

    cleaned_parquet: Path = Path("data/interim/cleaned_community_load_15min.parquet")
    customer_profile_csv: Path = Path("reports/profiling/customer_profile.csv")
    cleaning_report_json: Path = Path("reports/cleaning/cleaning_quality_report.json")
    source_interval_minutes: int = Field(default=15, ge=1)
    target_resolution_minutes: int = Field(default=60, ge=1)


class TransformationRulesConfig(BaseModel):
    """Mathematical aggregation, timestamp alignment, and incomplete-hour rules."""

    source_timestamp_offset_minutes: int = -15
    expected_intervals_per_hour: int = Field(default=4, ge=1)
    min_intervals_for_complete_hour: int = Field(default=4, ge=1)
    incomplete_hour_policy: Literal["flag_and_preserve", "drop_incomplete"] = "flag_and_preserve"


class TransformationOutputsConfig(BaseModel):
    """Output paths for processed hourly datasets and reports."""

    processed_dir: Path = Path("data/processed")
    hourly_parquet_filename: str = Field(default="community_load_hourly.parquet", min_length=1)
    hourly_csv_filename: str = Field(default="community_load_hourly.csv", min_length=1)
    customers_parquet_filename: str = Field(default="community_customers.parquet", min_length=1)
    customers_csv_filename: str = Field(default="community_customers.csv", min_length=1)
    report_dir: Path = Path("reports/transformation")
    report_json_filename: str = Field(default="transformation_report.json", min_length=1)
    report_md_filename: str = Field(default="transformation_summary.md", min_length=1)
    log_file: Path = Path("logs/transformation.jsonl")

    @property
    def hourly_parquet_path(self) -> Path:
        return self.processed_dir / self.hourly_parquet_filename

    @property
    def hourly_csv_path(self) -> Path:
        return self.processed_dir / self.hourly_csv_filename

    @property
    def customers_parquet_path(self) -> Path:
        return self.processed_dir / self.customers_parquet_filename

    @property
    def customers_csv_path(self) -> Path:
        return self.processed_dir / self.customers_csv_filename

    @property
    def report_json_path(self) -> Path:
        return self.report_dir / self.report_json_filename

    @property
    def report_md_path(self) -> Path:
        return self.report_dir / self.report_md_filename


class TransformationSettings(BaseModel):
    """Top-level validated Module 05 configuration."""

    dataset: DatasetMetadataConfig
    input: TransformationInputConfig = Field(default_factory=TransformationInputConfig)
    transformation: TransformationRulesConfig = Field(default_factory=TransformationRulesConfig)
    outputs: TransformationOutputsConfig = Field(default_factory=TransformationOutputsConfig)


def _apply_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    in_cfg = dict(merged.get("input") or {})
    if cleaned := os.getenv("GRIDSMART_CLEANED_PARQUET"):
        in_cfg["cleaned_parquet"] = cleaned
    merged["input"] = in_cfg

    out_cfg = dict(merged.get("outputs") or {})
    if proc_dir := os.getenv("GRIDSMART_PROCESSED_DIR"):
        out_cfg["processed_dir"] = proc_dir
    if rep_dir := os.getenv("GRIDSMART_TRANSFORMATION_REPORT_DIR"):
        out_cfg["report_dir"] = rep_dir
    if log_file := os.getenv("GRIDSMART_TRANSFORMATION_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_transformation_settings(
    config_path: str | Path | None = None,
) -> TransformationSettings:
    """Load and validate transformation configuration from YAML and environment overrides."""
    resolved = Path(
        config_path
        or os.getenv("GRIDSMART_TRANSFORMATION_CONFIG_PATH")
        or DEFAULT_TRANSFORMATION_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Transformation configuration file not found: {resolved}")
    try:
        raw = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(
            f"Invalid YAML in transformation config {resolved}: {exc}"
        ) from exc

    if not isinstance(raw, dict):
        raise ConfigurationError(
            f"Transformation configuration root in {resolved} must be a mapping"
        )

    merged = _apply_env_overrides(raw)
    try:
        return TransformationSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid transformation configuration values: {exc}") from exc
