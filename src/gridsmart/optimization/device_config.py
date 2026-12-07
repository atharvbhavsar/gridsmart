"""Configuration loading and validation for Module 11 flexible load modelling."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_DEVICES_CONFIG_PATH = Path("configs/devices.yaml")


class SimulationGeneralConfig(BaseModel):
    """Global seed, horizon, and modeling assumption metadata."""

    random_seed: int = 42
    horizon_hours: int = Field(default=24, ge=24, le=24)
    constant_power_assumption_note: str = Field(min_length=1)


class ScenarioCountsConfig(BaseModel):
    """Device counts by type for low/medium/high flexibility scenarios."""

    ev_charger: int = Field(ge=1)
    washing_machine: int = Field(ge=1)
    water_heater: int = Field(ge=1)
    water_pump: int = Field(ge=1)
    disabled_probability: float = Field(default=0.05, ge=0.0, lt=1.0)


class DeviceTemplateConfig(BaseModel):
    """Rated power, duration, interruptibility, and overnight window parameters."""

    power_kw_range: tuple[float, float]
    duration_hours_range: tuple[int, int]
    interruptible: bool
    overnight_probability: float = Field(ge=0.0, le=1.0)


class DevicesOutputsConfig(BaseModel):
    """Output paths for scenario JSON/CSV reports and structured logs."""

    scenarios_dir: Path = Path("reports/scenarios")
    log_file: Path = Path("logs/flexible_loads.jsonl")


class DeviceSettings(BaseModel):
    """Top-level validated configuration for Module 11 flexible-load simulation."""

    simulation: SimulationGeneralConfig
    scenarios: dict[str, ScenarioCountsConfig]
    device_templates: dict[str, DeviceTemplateConfig]
    outputs: DevicesOutputsConfig = Field(default_factory=DevicesOutputsConfig)


def _apply_device_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    out_cfg = dict(merged.get("outputs") or {})
    if scenarios_dir := os.getenv("GRIDSMART_SCENARIOS_DIR"):
        out_cfg["scenarios_dir"] = scenarios_dir
    if log_file := os.getenv("GRIDSMART_DEVICES_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_device_settings(config_path: str | Path | None = None) -> DeviceSettings:
    """Load and validate Module 11 flexible-load simulator configuration."""
    resolved = Path(
        config_path or os.getenv("GRIDSMART_DEVICES_CONFIG") or DEFAULT_DEVICES_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Devices configuration file not found: {resolved}")

    try:
        raw_content = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Failed to parse devices configuration YAML: {exc}") from exc

    if raw_content is None:
        raw_content = {}
    if not isinstance(raw_content, dict):
        raise ConfigurationError("Devices configuration root must be a YAML mapping")

    merged = _apply_device_env_overrides(raw_content)
    try:
        return DeviceSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid devices configuration: {exc}") from exc
