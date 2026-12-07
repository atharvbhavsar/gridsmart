"""Configuration loading and validation for Module 06 feature engineering."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

from gridsmart.exceptions import ConfigurationError

DEFAULT_FEATURES_CONFIG_PATH = Path("configs/features.yaml")


class FeatureDatasetConfig(BaseModel):
    """Dataset version and target metadata for feature generation."""

    dataset_id: str = Field(min_length=1)
    feature_version: str = Field(min_length=1)
    target_column: str = Field(default="avg_power_kw", min_length=1)
    timestamp_column: str = Field(default="timestamp_start", min_length=1)
    target_unit: Literal["kW"] = "kW"
    resolution_minutes: int = Field(default=60, ge=1)


class FeatureInputConfig(BaseModel):
    """Input hourly dataset paths."""

    hourly_parquet: Path = Path("data/processed/community_load_hourly.parquet")
    transformation_report_json: Path = Path("reports/transformation/transformation_report.json")


class FeatureDefinitionsConfig(BaseModel):
    """Feature lag, rolling, calendar, and warm-up handling configuration."""

    lag_hours: list[int] = Field(default_factory=lambda: [1, 2, 24, 48, 168])
    rolling_windows_hours: list[int] = Field(default_factory=lambda: [24, 168])
    include_cyclical: bool = True
    include_quality_lags: bool = True
    insufficient_history_policy: Literal["drop_and_log", "raise"] = "drop_and_log"

    @model_validator(mode="after")
    def _validate_positive_windows(self) -> FeatureDefinitionsConfig:
        if not self.lag_hours or any(h <= 0 for h in self.lag_hours):
            raise ValueError("All lag_hours must be positive integers")
        if not self.rolling_windows_hours or any(w <= 0 for w in self.rolling_windows_hours):
            raise ValueError("All rolling_windows_hours must be positive integers")
        return self


class ChronologicalSplitConfig(BaseModel):
    """70/15/15 chronological train/validation/test split ratios."""

    train_ratio: float = Field(default=0.70, gt=0.0, lt=1.0)
    validation_ratio: float = Field(default=0.15, gt=0.0, lt=1.0)
    test_ratio: float = Field(default=0.15, gt=0.0, lt=1.0)
    evaluation_window_hours: int = Field(default=24, ge=1)
    align_to_evaluation_window: bool = True

    @model_validator(mode="after")
    def _validate_sum(self) -> ChronologicalSplitConfig:
        total = self.train_ratio + self.validation_ratio + self.test_ratio
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Split ratios must sum to 1.0, got {total}")
        return self


class FeatureOutputsConfig(BaseModel):
    """Output paths for feature splits, schema dictionary, and reports."""

    processed_dir: Path = Path("data/processed")
    train_filename: str = Field(default="features_train.parquet", min_length=1)
    validation_filename: str = Field(default="features_validation.parquet", min_length=1)
    test_filename: str = Field(default="features_test.parquet", min_length=1)
    report_dir: Path = Path("reports/features")
    schema_json_filename: str = Field(default="feature_schema.json", min_length=1)
    report_json_filename: str = Field(default="feature_engineering_report.json", min_length=1)
    report_md_filename: str = Field(default="feature_engineering_report.md", min_length=1)
    log_file: Path = Path("logs/features.jsonl")

    @property
    def train_path(self) -> Path:
        return self.processed_dir / self.train_filename

    @property
    def validation_path(self) -> Path:
        return self.processed_dir / self.validation_filename

    @property
    def test_path(self) -> Path:
        return self.processed_dir / self.test_filename

    @property
    def schema_json_path(self) -> Path:
        return self.report_dir / self.schema_json_filename

    @property
    def report_json_path(self) -> Path:
        return self.report_dir / self.report_json_filename

    @property
    def report_md_path(self) -> Path:
        return self.report_dir / self.report_md_filename


class FeatureSettings(BaseModel):
    """Top-level validated Module 06 feature engineering settings."""

    dataset: FeatureDatasetConfig
    input: FeatureInputConfig = Field(default_factory=FeatureInputConfig)
    features: FeatureDefinitionsConfig = Field(default_factory=FeatureDefinitionsConfig)
    split: ChronologicalSplitConfig = Field(default_factory=ChronologicalSplitConfig)
    outputs: FeatureOutputsConfig = Field(default_factory=FeatureOutputsConfig)


def _apply_feature_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    in_cfg = dict(merged.get("input") or {})
    if hourly := os.getenv("GRIDSMART_HOURLY_PARQUET"):
        in_cfg["hourly_parquet"] = hourly
    merged["input"] = in_cfg

    out_cfg = dict(merged.get("outputs") or {})
    if proc_dir := os.getenv("GRIDSMART_PROCESSED_DIR"):
        out_cfg["processed_dir"] = proc_dir
    if rep_dir := os.getenv("GRIDSMART_FEATURES_REPORT_DIR"):
        out_cfg["report_dir"] = rep_dir
    if log_file := os.getenv("GRIDSMART_FEATURES_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_feature_settings(config_path: str | Path | None = None) -> FeatureSettings:
    """Load and validate feature configuration from YAML and environment overrides."""
    resolved = Path(
        config_path or os.getenv("GRIDSMART_FEATURES_CONFIG_PATH") or DEFAULT_FEATURES_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Feature configuration file not found: {resolved}")
    try:
        raw = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in feature config {resolved}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigurationError(f"Feature configuration root in {resolved} must be a mapping")

    merged = _apply_feature_env_overrides(raw)
    try:
        return FeatureSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid feature configuration values: {exc}") from exc
