"""Configuration loading and validation for Module 08 tuning and test evaluation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError
from gridsmart.forecasting.config import ForecastingInputConfig

DEFAULT_TUNING_CONFIG_PATH = Path("configs/tuning.yaml")


class XGBoostTrialConfig(BaseModel):
    """Hyperparameter configuration for a single controlled XGBoost tuning trial."""

    trial_id: str = Field(min_length=1)
    n_estimators: int = Field(ge=1)
    learning_rate: float = Field(gt=0.0)
    max_depth: int = Field(ge=1)
    subsample: float = Field(gt=0.0, le=1.0)
    colsample_bytree: float = Field(gt=0.0, le=1.0)
    reg_lambda: float = Field(ge=0.0)
    reg_alpha: float = Field(default=0.0, ge=0.0)


class RandomForestTrialConfig(BaseModel):
    """Hyperparameter configuration for a single controlled Random Forest tuning trial."""

    trial_id: str = Field(min_length=1)
    n_estimators: int = Field(ge=1)
    max_depth: int | None = Field(default=16, ge=1)
    min_samples_leaf: int = Field(default=4, ge=1)


def _default_xgb_grid() -> list[XGBoostTrialConfig]:
    return [
        XGBoostTrialConfig(
            trial_id="xgb_lr05_d6_n400_sub85_l1",
            n_estimators=400,
            learning_rate=0.05,
            max_depth=6,
            subsample=0.85,
            colsample_bytree=0.85,
            reg_lambda=1.0,
            reg_alpha=0.0,
        ),
        XGBoostTrialConfig(
            trial_id="xgb_lr03_d5_n500_sub80_l5",
            n_estimators=500,
            learning_rate=0.03,
            max_depth=5,
            subsample=0.80,
            colsample_bytree=0.80,
            reg_lambda=5.0,
            reg_alpha=0.5,
        ),
    ]


def _default_rf_grid() -> list[RandomForestTrialConfig]:
    return [
        RandomForestTrialConfig(
            trial_id="rf_n100_d16_leaf4",
            n_estimators=100,
            max_depth=16,
            min_samples_leaf=4,
        )
    ]


class TuningSearchConfig(BaseModel):
    """Controlled search budget and model-freezing policy for Module 08."""

    horizon_hours: int = Field(default=24, ge=1)
    primary_selection_metric: str = Field(default="wape_pct", min_length=1)
    random_seed: int = 42
    n_jobs: int = 1
    retrain_on_train_val: bool = True
    evaluate_direct_comparison: bool = True
    xgboost_grid: list[XGBoostTrialConfig] = Field(default_factory=_default_xgb_grid, min_length=1)
    random_forest_grid: list[RandomForestTrialConfig] = Field(
        default_factory=_default_rf_grid, min_length=1
    )


class TuningOutputsConfig(BaseModel):
    """Output paths for Module 08 frozen model card, tuning CSVs, and test figures."""

    models_dir: Path = Path("models/module_08")
    report_dir: Path = Path("reports/tuning")
    figures_dir: Path = Path("reports/tuning/figures")
    log_file: Path = Path("logs/tuning.jsonl")


class TuningSettings(BaseModel):
    """Top-level validated configuration for Module 08."""

    input: ForecastingInputConfig = Field(default_factory=ForecastingInputConfig)
    tuning: TuningSearchConfig = Field(default_factory=TuningSearchConfig)
    outputs: TuningOutputsConfig = Field(default_factory=TuningOutputsConfig)


def _apply_tuning_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    out_cfg = dict(merged.get("outputs") or {})
    if models_dir := os.getenv("GRIDSMART_M08_MODELS_DIR"):
        out_cfg["models_dir"] = models_dir
    if report_dir := os.getenv("GRIDSMART_TUNING_REPORT_DIR"):
        out_cfg["report_dir"] = report_dir
    if log_file := os.getenv("GRIDSMART_TUNING_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_tuning_settings(config_path: str | Path | None = None) -> TuningSettings:
    """Load and validate Module 08 hyperparameter tuning configuration."""
    resolved = Path(
        config_path or os.getenv("GRIDSMART_TUNING_CONFIG") or DEFAULT_TUNING_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Tuning configuration file not found: {resolved}")

    try:
        raw_content = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Failed to parse tuning configuration YAML: {exc}") from exc

    if raw_content is None:
        raw_content = {}
    if not isinstance(raw_content, dict):
        raise ConfigurationError("Tuning configuration root must be a YAML mapping")

    merged = _apply_tuning_env_overrides(raw_content)
    try:
        return TuningSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid tuning configuration: {exc}") from exc
