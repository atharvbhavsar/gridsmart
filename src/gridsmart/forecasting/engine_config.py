"""Configuration loading and validation for Module 09 24-hour forecasting engine."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_ENGINE_CONFIG_PATH = Path("configs/engine.yaml")


class EngineModelConfig(BaseModel):
    """Approved Module 08 model artifact and feature schema locations."""

    model_dir: Path = Path("models/module_08")
    final_model_filename: str = "final_model.joblib"
    frozen_selection_filename: str = "frozen_selection.json"
    feature_schema_json: Path = Path("reports/features/feature_schema.json")
    feature_config_yaml: Path = Path("configs/features.yaml")
    require_verified_checksum: bool = False


class EngineDataConfig(BaseModel):
    """Default historical dataset settings for replay and validation."""

    default_hourly_parquet: Path = Path("data/processed/community_load_hourly.parquet")
    dataset_id: str = Field(default="uci_eld_2012_2014_community_v1", min_length=1)


class EngineForecastConfig(BaseModel):
    """Horizon and physical prediction validity guardrails."""

    horizon_hours: int = Field(default=24, ge=24, le=24)
    min_valid_kw: float = Field(default=0.0, ge=0.0)
    max_valid_kw: float = Field(default=2000000.0, gt=0.0)
    out_of_bounds_policy: Literal["raise", "clip_lower_zero"] = "raise"
    allow_uncertainty_intervals: bool = False


class EngineOutputsConfig(BaseModel):
    """Artifact and log output paths for CLI forecast examples."""

    examples_dir: Path = Path("reports/forecast_engine")
    log_file: Path = Path("logs/forecast_engine.jsonl")


class EngineSettings(BaseModel):
    """Top-level validated configuration for Module 09 forecasting engine."""

    model: EngineModelConfig = Field(default_factory=EngineModelConfig)
    data: EngineDataConfig = Field(default_factory=EngineDataConfig)
    forecasting: EngineForecastConfig = Field(default_factory=EngineForecastConfig)
    outputs: EngineOutputsConfig = Field(default_factory=EngineOutputsConfig)


def _apply_engine_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    model_cfg = dict(merged.get("model") or {})
    if model_dir := os.getenv("GRIDSMART_ENGINE_MODEL_DIR"):
        model_cfg["model_dir"] = model_dir
    merged["model"] = model_cfg

    out_cfg = dict(merged.get("outputs") or {})
    if examples_dir := os.getenv("GRIDSMART_ENGINE_EXAMPLES_DIR"):
        out_cfg["examples_dir"] = examples_dir
    if log_file := os.getenv("GRIDSMART_ENGINE_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_engine_settings(config_path: str | Path | None = None) -> EngineSettings:
    """Load and validate Module 09 forecasting engine configuration."""
    resolved = Path(
        config_path or os.getenv("GRIDSMART_ENGINE_CONFIG") or DEFAULT_ENGINE_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Engine configuration file not found: {resolved}")

    try:
        raw_content = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Failed to parse engine configuration YAML: {exc}") from exc

    if raw_content is None:
        raw_content = {}
    if not isinstance(raw_content, dict):
        raise ConfigurationError("Engine configuration root must be a YAML mapping")

    merged = _apply_engine_env_overrides(raw_content)
    try:
        return EngineSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid engine configuration: {exc}") from exc
