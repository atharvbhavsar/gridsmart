"""Configuration loading and validation for Module 04 data cleaning."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_CLEANING_CONFIG_PATH = Path("configs/cleaning.yaml")


class CleaningInputConfig(BaseModel):
    """Source raw data and customer-selection input settings."""

    raw_file: Path = Path("data/raw/LD2011_2014.txt")
    customer_profile_file: Path = Path("reports/profiling/customer_profile.csv")
    encoding: str = Field(default="utf-8", min_length=1)
    delimiter: str = Field(default=";", min_length=1, max_length=1)
    quotechar: str = Field(default='"', min_length=1, max_length=1)
    decimal_separator: str = Field(default=",", min_length=1, max_length=1)
    timestamp_format: str = Field(default="%Y-%m-%d %H:%M:%S", min_length=1)
    timezone: str = Field(default="Europe/Lisbon", min_length=1)
    sampling_minutes: int = Field(default=15, ge=1)


class CleaningOutputsConfig(BaseModel):
    """Output paths for cleaned interim data, rejected records, and audit reports."""

    interim_dir: Path = Path("data/interim")
    cleaned_filename: str = Field(default="cleaned_community_load_15min.parquet", min_length=1)
    rejected_filename: str = Field(default="rejected_records.parquet", min_length=1)
    operations_log_filename: str = Field(default="cleaning_operations_log.parquet", min_length=1)
    report_dir: Path = Path("reports/cleaning")
    quality_report_filename: str = Field(default="cleaning_quality_report.json", min_length=1)
    quality_summary_filename: str = Field(default="cleaning_quality_summary.md", min_length=1)
    log_file: Path = Path("logs/cleaning.jsonl")

    @property
    def cleaned_path(self) -> Path:
        return self.interim_dir / self.cleaned_filename

    @property
    def rejected_path(self) -> Path:
        return self.interim_dir / self.rejected_filename

    @property
    def operations_log_path(self) -> Path:
        return self.interim_dir / self.operations_log_filename

    @property
    def quality_report_path(self) -> Path:
        return self.report_dir / self.quality_report_filename

    @property
    def quality_summary_path(self) -> Path:
        return self.report_dir / self.quality_summary_filename


class CleaningWindowConfig(BaseModel):
    """Time-window alignment and strict training boundary for learned thresholds."""

    start_timestamp: str = Field(default="2012-01-01 00:15:00", min_length=1)
    end_timestamp: str = Field(default="2015-01-01 00:00:00", min_length=1)
    train_end_timestamp: str = Field(default="2014-01-01 00:00:00", min_length=1)


class CleaningPoliciesConfig(BaseModel):
    """Configurable policies for duplicates, invalid values, gaps, and causal imputation."""

    duplicate_timestamp_policy: Literal["keep_first", "mean", "reject_all"] = "keep_first"
    negative_value_policy: Literal["impute_causal", "quarantine_row"] = "impute_causal"
    nonfinite_value_policy: Literal["impute_causal", "quarantine_row"] = "impute_causal"
    missing_timestamp_policy: Literal["reindex_and_impute_causal", "quarantine_only"] = (
        "reindex_and_impute_causal"
    )
    max_causal_ffill_steps: int = Field(default=4, ge=0)
    seasonal_lag_steps: int = Field(default=672, ge=1)
    fallback_daily_lag_steps: int = Field(default=96, ge=1)
    quarantine_if_unimputable: bool = True


class DstCleaningConfig(BaseModel):
    """Daylight-saving-time handling policies."""

    march_zero_policy: Literal["impute_causal", "flag_only"] = "impute_causal"
    march_dst_years: list[int] = Field(default_factory=lambda: [2012, 2013, 2014])
    october_double_policy: Literal["halve_aggregated", "flag_only"] = "halve_aggregated"
    october_dst_years: list[int] = Field(default_factory=lambda: [2012, 2013, 2014])
    october_spike_ratio_threshold: float = Field(default=1.4, gt=1.0)


class SpikeDetectionConfig(BaseModel):
    """Training-fitted spike detection configuration (flagging without removing peaks)."""

    mad_multiplier: float = Field(default=10.0, gt=0.0)
    p99_multiplier: float = Field(default=1.5, gt=1.0)
    action: Literal["flag_only"] = "flag_only"


class CleaningSettings(BaseModel):
    """Top-level validated Module 04 cleaning configuration."""

    input: CleaningInputConfig = Field(default_factory=CleaningInputConfig)
    outputs: CleaningOutputsConfig = Field(default_factory=CleaningOutputsConfig)
    window: CleaningWindowConfig = Field(default_factory=CleaningWindowConfig)
    policies: CleaningPoliciesConfig = Field(default_factory=CleaningPoliciesConfig)
    dst: DstCleaningConfig = Field(default_factory=DstCleaningConfig)
    spike_detection: SpikeDetectionConfig = Field(default_factory=SpikeDetectionConfig)


def _apply_cleaning_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    in_cfg = dict(merged.get("input") or {})
    if raw_file := os.getenv("GRIDSMART_RAW_FILE"):
        in_cfg["raw_file"] = raw_file
    if cust_file := os.getenv("GRIDSMART_CUSTOMER_PROFILE_FILE"):
        in_cfg["customer_profile_file"] = cust_file
    merged["input"] = in_cfg

    out_cfg = dict(merged.get("outputs") or {})
    if interim_dir := os.getenv("GRIDSMART_INTERIM_DIR"):
        out_cfg["interim_dir"] = interim_dir
    if report_dir := os.getenv("GRIDSMART_CLEANING_REPORT_DIR"):
        out_cfg["report_dir"] = report_dir
    if log_file := os.getenv("GRIDSMART_CLEANING_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_cleaning_settings(config_path: str | Path | None = None) -> CleaningSettings:
    """Load and validate cleaning configuration from YAML and environment overrides."""
    resolved = Path(
        config_path or os.getenv("GRIDSMART_CLEANING_CONFIG_PATH") or DEFAULT_CLEANING_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Cleaning configuration file not found: {resolved}")
    try:
        raw = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in cleaning config {resolved}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigurationError(f"Cleaning configuration root in {resolved} must be a mapping")

    merged = _apply_cleaning_env_overrides(raw)
    try:
        return CleaningSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid cleaning configuration values: {exc}") from exc
