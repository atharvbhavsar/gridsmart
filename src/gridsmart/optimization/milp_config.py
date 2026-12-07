"""Configuration loading and validation for Module 12 MILP peak load optimization."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_OPTIMIZATION_CONFIG_PATH = Path("configs/optimization.yaml")


class SolverConfig(BaseModel):
    """HiGHS solver runtime, determinism, and optimality gap settings."""

    name: Literal["HiGHS"] = "HiGHS"
    time_limit_seconds: float = Field(default=30.0, gt=0.0)
    mip_rel_gap: float = Field(default=0.0, ge=0.0)
    threads: int = Field(default=1, ge=1)
    random_seed: int = 42
    msg: bool = False


class OptimizationPolicyConfig(BaseModel):
    """Horizon, hard grid limit, secondary objective, and validation tolerances."""

    horizon_hours: int = Field(default=24, ge=24, le=24)
    beyond_horizon_policy: Literal["reject", "clip_to_horizon_if_feasible"] = "reject"
    hard_capacity_kw: float | None = Field(default=None, gt=0.0)
    minimize_start_deviation: bool = True
    secondary_peak_tolerance_kw: float = Field(default=1e-3, ge=0.0)
    validation_tolerance_kw: float = Field(default=1e-3, gt=0.0)
    peak_comparison_tolerance_kw: float = Field(default=1e-3, gt=0.0)


class OptimizationOutputsConfig(BaseModel):
    """Output paths for optimization reports, solver logs, and structured logs."""

    report_dir: Path = Path("reports/optimization")
    log_file: Path = Path("logs/optimization.jsonl")


class OptimizationSettings(BaseModel):
    """Top-level validated configuration for Module 12 MILP optimization."""

    solver: SolverConfig = Field(default_factory=SolverConfig)
    optimization: OptimizationPolicyConfig = Field(default_factory=OptimizationPolicyConfig)
    outputs: OptimizationOutputsConfig = Field(default_factory=OptimizationOutputsConfig)


def _apply_opt_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    out_cfg = dict(merged.get("outputs") or {})
    if report_dir := os.getenv("GRIDSMART_OPT_REPORT_DIR"):
        out_cfg["report_dir"] = report_dir
    if log_file := os.getenv("GRIDSMART_OPT_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_optimization_settings(config_path: str | Path | None = None) -> OptimizationSettings:
    """Load and validate Module 12 MILP optimization configuration."""
    resolved = Path(
        config_path or os.getenv("GRIDSMART_OPT_CONFIG") or DEFAULT_OPTIMIZATION_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Optimization configuration file not found: {resolved}")

    try:
        raw_content = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Failed to parse optimization configuration YAML: {exc}") from exc

    if raw_content is None:
        raw_content = {}
    if not isinstance(raw_content, dict):
        raise ConfigurationError("Optimization configuration root must be a YAML mapping")

    merged = _apply_opt_env_overrides(raw_content)
    try:
        return OptimizationSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid optimization configuration: {exc}") from exc
