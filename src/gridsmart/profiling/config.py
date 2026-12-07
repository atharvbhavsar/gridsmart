"""Configuration loading and validation for Module 03 data profiling."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_PROFILING_CONFIG_PATH = Path("configs/profiling.yaml")


class ProfilingInputConfig(BaseModel):
    """Source dataset format and path settings for profiling."""

    raw_file: Path = Path("data/raw/LD2011_2014.txt")
    encoding: str = Field(default="utf-8", min_length=1)
    delimiter: str = Field(default=";", min_length=1, max_length=1)
    quotechar: str = Field(default='"', min_length=1, max_length=1)
    decimal_separator: str = Field(default=",", min_length=1, max_length=1)
    timestamp_format: str = Field(default="%Y-%m-%d %H:%M:%S", min_length=1)
    timezone: str = Field(default="Europe/Lisbon", min_length=1)
    sampling_minutes: int = Field(default=15, ge=1)


class ProfilingOutputsConfig(BaseModel):
    """Output paths for machine-readable reports, charts, and logs."""

    report_dir: Path = Path("reports/profiling")
    figures_dir: Path = Path("reports/figures")
    quality_report_filename: str = Field(default="data_quality_report.json", min_length=1)
    customer_profile_filename: str = Field(default="customer_profile.csv", min_length=1)
    customer_selection_filename: str = Field(default="customer_selection_report.md", min_length=1)
    cleaning_rules_filename: str = Field(default="recommended_cleaning_rules.md", min_length=1)
    log_file: Path = Path("logs/profiling.jsonl")

    @property
    def quality_report_path(self) -> Path:
        return self.report_dir / self.quality_report_filename

    @property
    def customer_profile_path(self) -> Path:
        return self.report_dir / self.customer_profile_filename

    @property
    def customer_selection_path(self) -> Path:
        return self.report_dir / self.customer_selection_filename

    @property
    def cleaning_rules_path(self) -> Path:
        return self.report_dir / self.cleaning_rules_filename


class CustomerSelectionRulesConfig(BaseModel):
    """Transparent, reproducible rules for selecting community candidate customers."""

    max_missing_fraction: float = Field(default=0.0, ge=0.0, le=1.0)
    max_negative_count: int = Field(default=0, ge=0)
    max_infinite_count: int = Field(default=0, ge=0)
    max_first_nonzero_timestamp: str = Field(default="2012-01-01 00:00:00", min_length=1)
    min_last_nonzero_timestamp: str = Field(default="2014-12-01 00:00:00", min_length=1)
    max_active_zero_fraction: float = Field(default=0.02, ge=0.0, le=1.0)
    max_consecutive_active_zero_intervals: int = Field(default=96, ge=0)
    min_mean_kw: float = Field(default=0.1, ge=0.0)
    min_std_kw: float = Field(default=0.01, ge=0.0)


class ProfilingSettings(BaseModel):
    """Top-level validated configuration for Module 03 profiling."""

    input: ProfilingInputConfig = Field(default_factory=ProfilingInputConfig)
    outputs: ProfilingOutputsConfig = Field(default_factory=ProfilingOutputsConfig)
    customer_selection: CustomerSelectionRulesConfig = Field(
        default_factory=CustomerSelectionRulesConfig
    )
    extreme_iqr_multiplier: float = Field(default=3.0, gt=0.0)
    chunk_size_rows: int = Field(default=20_000, ge=1)


def _apply_profiling_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    in_cfg = dict(merged.get("input") or {})
    if raw_file := os.getenv("GRIDSMART_RAW_FILE"):
        in_cfg["raw_file"] = raw_file
    merged["input"] = in_cfg

    out_cfg = dict(merged.get("outputs") or {})
    if report_dir := os.getenv("GRIDSMART_PROFILING_REPORT_DIR"):
        out_cfg["report_dir"] = report_dir
    if figures_dir := os.getenv("GRIDSMART_PROFILING_FIGURES_DIR"):
        out_cfg["figures_dir"] = figures_dir
    if log_file := os.getenv("GRIDSMART_PROFILING_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_profiling_settings(config_path: str | Path | None = None) -> ProfilingSettings:
    """Load and validate profiling configuration from YAML and environment overrides."""
    resolved = Path(
        config_path or os.getenv("GRIDSMART_PROFILING_CONFIG_PATH") or DEFAULT_PROFILING_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Profiling configuration file not found: {resolved}")
    try:
        raw = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in profiling config {resolved}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigurationError(f"Profiling configuration root in {resolved} must be a mapping")

    merged = _apply_profiling_env_overrides(raw)
    try:
        return ProfilingSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid profiling configuration values: {exc}") from exc
