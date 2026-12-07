"""Configuration loading and validation for Module 10 peak demand detection."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

from gridsmart.exceptions import ConfigurationError

DEFAULT_PEAK_CONFIG_PATH = Path("configs/peak_risk.yaml")


class CapacityReferenceConfig(BaseModel):
    """Optional simulated or documented capacity reference."""

    configured_capacity_kw: float | None = Field(default=360000.0, gt=0.0)
    is_simulated_capacity: bool = True
    capacity_label: str = Field(
        default="Simulated community demonstration reference capacity", min_length=1
    )


class RiskThresholdsConfig(BaseModel):
    """Utilization percentage thresholds partitioning Normal/High/Critical/Overload."""

    high_pct: float = Field(default=75.0, gt=0.0)
    critical_pct: float = Field(default=90.0, gt=0.0)
    overload_pct: float = Field(default=100.0, gt=0.0)
    peak_tie_tolerance_kw: float = Field(default=1e-9, ge=0.0)

    @model_validator(mode="after")
    def _validate_increasing_thresholds(self) -> RiskThresholdsConfig:
        if not (self.high_pct < self.critical_pct < self.overload_pct):
            raise ValueError(
                "Thresholds must strictly satisfy high_pct < critical_pct < overload_pct"
            )
        return self


class PeakOutputsConfig(BaseModel):
    """Output paths for peak detection reports and logs."""

    report_dir: Path = Path("reports/peak_detection")
    log_file: Path = Path("logs/peak_detection.jsonl")


class PeakRiskSettings(BaseModel):
    """Top-level validated configuration for Module 10 peak demand detection."""

    capacity: CapacityReferenceConfig = Field(default_factory=CapacityReferenceConfig)
    thresholds: RiskThresholdsConfig = Field(default_factory=RiskThresholdsConfig)
    outputs: PeakOutputsConfig = Field(default_factory=PeakOutputsConfig)


def _apply_peak_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    out_cfg = dict(merged.get("outputs") or {})
    if report_dir := os.getenv("GRIDSMART_PEAK_REPORT_DIR"):
        out_cfg["report_dir"] = report_dir
    if log_file := os.getenv("GRIDSMART_PEAK_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_peak_risk_settings(config_path: str | Path | None = None) -> PeakRiskSettings:
    """Load and validate Module 10 peak detection configuration."""
    resolved = Path(config_path or os.getenv("GRIDSMART_PEAK_CONFIG") or DEFAULT_PEAK_CONFIG_PATH)
    if not resolved.exists():
        raise ConfigurationError(f"Peak risk configuration file not found: {resolved}")

    try:
        raw_content = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Failed to parse peak risk configuration YAML: {exc}") from exc

    if raw_content is None:
        raw_content = {}
    if not isinstance(raw_content, dict):
        raise ConfigurationError("Peak risk configuration root must be a YAML mapping")

    merged = _apply_peak_env_overrides(raw_content)
    try:
        return PeakRiskSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid peak risk configuration: {exc}") from exc
