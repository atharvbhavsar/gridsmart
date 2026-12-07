"""Configuration loading and validation for Module 13 optimization evaluation."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_EVAL_CONFIG_PATH = Path("configs/evaluation.yaml")


class EvaluationDayConfig(BaseModel):
    """Held-out evaluation origin date with contextual category."""

    date: str = Field(min_length=1)
    day_category: str = Field(min_length=1)
    notes: str = ""


class EvaluationInputConfig(BaseModel):
    """Input dataset and downstream module config paths."""

    hourly_parquet: Path = Path("data/processed/community_load_hourly.parquet")
    engine_config_yaml: Path = Path("configs/engine.yaml")
    devices_config_yaml: Path = Path("configs/devices.yaml")
    optimization_config_yaml: Path = Path("configs/optimization.yaml")


class ExperimentConfig(BaseModel):
    """Experiment scenarios, held-out dates, and oracle benchmark settings."""

    random_seed: int = 42
    include_oracle_reference: bool = True
    evaluation_days: list[EvaluationDayConfig] = Field(min_length=1)
    flexibility_scenarios: list[str] = Field(
        default_factory=lambda: ["low", "medium", "high", "limited_flexibility"],
        min_length=1,
    )


class EvaluationOutputsConfig(BaseModel):
    """Output paths for Module 13 CSV/JSON/Markdown reports and figures."""

    report_dir: Path = Path("reports/optimization_eval")
    figures_dir: Path = Path("reports/optimization_eval/figures")
    log_file: Path = Path("logs/optimization_eval.jsonl")


class EvaluationSettings(BaseModel):
    """Top-level validated configuration for Module 13 optimization evaluation."""

    input: EvaluationInputConfig = Field(default_factory=EvaluationInputConfig)
    experiment: ExperimentConfig
    outputs: EvaluationOutputsConfig = Field(default_factory=EvaluationOutputsConfig)


def load_evaluation_settings(config_path: str | Path | None = None) -> EvaluationSettings:
    """Load and validate Module 13 optimization evaluation configuration."""
    resolved = Path(config_path or os.getenv("GRIDSMART_EVAL_CONFIG") or DEFAULT_EVAL_CONFIG_PATH)
    if not resolved.exists():
        raise ConfigurationError(f"Evaluation configuration file not found: {resolved}")

    try:
        raw_content = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Failed to parse evaluation YAML: {exc}") from exc

    if raw_content is None or not isinstance(raw_content, dict):
        raise ConfigurationError("Evaluation configuration root must be a YAML mapping")

    try:
        return EvaluationSettings.model_validate(raw_content)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid evaluation configuration: {exc}") from exc
