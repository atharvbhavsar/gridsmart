"""Configuration loading and validation for Module 07 forecasting."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_FORECASTING_CONFIG_PATH = Path("configs/forecasting.yaml")


class ForecastingInputConfig(BaseModel):
    """Input splits, hourly history, and feature schema paths."""

    hourly_parquet: Path = Path("data/processed/community_load_hourly.parquet")
    train_parquet: Path = Path("data/processed/features_train.parquet")
    validation_parquet: Path = Path("data/processed/features_validation.parquet")
    test_parquet: Path = Path("data/processed/features_test.parquet")
    feature_schema_json: Path = Path("reports/features/feature_schema.json")
    feature_config_yaml: Path = Path("configs/features.yaml")


class ForecastingEvaluationConfig(BaseModel):
    """Walk-forward horizon and model selection parameters."""

    horizon_hours: int = Field(default=24, ge=1)
    primary_selection_metric: str = Field(default="wape_pct", min_length=1)
    random_seed: int = 42


class RandomForestParamsConfig(BaseModel):
    """Initial Random Forest Regressor baseline hyperparameters."""

    n_estimators: int = Field(default=200, ge=1)
    max_depth: int | None = Field(default=16, ge=1)
    min_samples_leaf: int = Field(default=4, ge=1)
    n_jobs: int = 1


class XGBoostParamsConfig(BaseModel):
    """Initial XGBoost Regressor baseline hyperparameters."""

    n_estimators: int = Field(default=400, ge=1)
    learning_rate: float = Field(default=0.05, gt=0.0)
    max_depth: int = Field(default=6, ge=1)
    subsample: float = Field(default=0.85, gt=0.0, le=1.0)
    colsample_bytree: float = Field(default=0.85, gt=0.0, le=1.0)
    reg_lambda: float = Field(default=1.0, ge=0.0)
    n_jobs: int = 1


class ForecastingModelsConfig(BaseModel):
    """Model hyperparameter blocks."""

    random_forest: RandomForestParamsConfig = Field(default_factory=RandomForestParamsConfig)
    xgboost: XGBoostParamsConfig = Field(default_factory=XGBoostParamsConfig)


class ForecastingOutputsConfig(BaseModel):
    """Output directories for saved artifacts, reports, figures, and logs."""

    models_dir: Path = Path("models/module_07")
    report_dir: Path = Path("reports/forecasting")
    figures_dir: Path = Path("reports/forecasting/figures")
    log_file: Path = Path("logs/forecasting.jsonl")


class ForecastingSettings(BaseModel):
    """Top-level validated configuration for Module 07."""

    input: ForecastingInputConfig = Field(default_factory=ForecastingInputConfig)
    evaluation: ForecastingEvaluationConfig = Field(default_factory=ForecastingEvaluationConfig)
    models: ForecastingModelsConfig = Field(default_factory=ForecastingModelsConfig)
    outputs: ForecastingOutputsConfig = Field(default_factory=ForecastingOutputsConfig)


def _apply_forecasting_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    out_cfg = dict(merged.get("outputs") or {})
    if models_dir := os.getenv("GRIDSMART_MODELS_DIR"):
        out_cfg["models_dir"] = models_dir
    if report_dir := os.getenv("GRIDSMART_FORECASTING_REPORT_DIR"):
        out_cfg["report_dir"] = report_dir
    if log_file := os.getenv("GRIDSMART_FORECASTING_LOG_FILE"):
        out_cfg["log_file"] = log_file
    merged["outputs"] = out_cfg
    return merged


def load_forecasting_settings(config_path: str | Path | None = None) -> ForecastingSettings:
    """Load and validate Module 07 forecasting configuration."""
    resolved = Path(
        config_path
        or os.getenv("GRIDSMART_FORECASTING_CONFIG_PATH")
        or DEFAULT_FORECASTING_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Forecasting configuration file not found: {resolved}")
    try:
        raw = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in forecasting config {resolved}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigurationError(f"Forecasting configuration root in {resolved} must be a mapping")

    merged = _apply_forecasting_env_overrides(raw)
    try:
        return ForecastingSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid forecasting configuration values: {exc}") from exc
