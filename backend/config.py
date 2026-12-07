"""FastAPI backend configuration loader with strict secret & CORS allowlist guards."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, SecretStr, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_API_CONFIG_PATH = Path("configs/api.yaml")


class ApiServerConfig(BaseModel):
    """API title, version, and explicit CORS allowlist."""

    title: str = "GridSmart Energy Forecasting & Peak Optimization API"
    version: str = "0.1.0"
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    max_request_bytes: int = Field(default=2_097_152, ge=1024, le=104_857_600)


class ApiSecurityConfig(BaseModel):
    """Authentication configuration (opt-in API key enforcement)."""

    require_api_key: bool = False
    api_key_header: str = "X-API-Key"
    api_key: SecretStr | None = None


class ApiExecutionConfig(BaseModel):
    """Bounded worker pool and timeout guardrails for solver jobs."""

    max_optimization_workers: int = Field(default=2, ge=1, le=16)
    max_pending_jobs: int = Field(default=8, ge=1, le=100)
    optimization_timeout_seconds: float = Field(default=35.0, gt=0.0)
    default_dataset_id: str = "uci_eld_2012_2014_community_v1"


class ApiPathsConfig(BaseModel):
    """Module config and artifact directory locations."""

    engine_config_yaml: Path = Path("configs/engine.yaml")
    peak_config_yaml: Path = Path("configs/peak_risk.yaml")
    devices_config_yaml: Path = Path("configs/devices.yaml")
    optimization_config_yaml: Path = Path("configs/optimization.yaml")
    reports_root: Path = Path("reports")
    models_root: Path = Path("models")
    log_file: Path = Path("logs/backend_api.jsonl")


class ApiSettings(BaseModel):
    """Top-level validated FastAPI backend configuration."""

    server: ApiServerConfig = Field(default_factory=ApiServerConfig)
    security: ApiSecurityConfig = Field(default_factory=ApiSecurityConfig)
    execution: ApiExecutionConfig = Field(default_factory=ApiExecutionConfig)
    paths: ApiPathsConfig = Field(default_factory=ApiPathsConfig)


def _apply_api_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    srv = dict(merged.get("server") or {})
    if origins_env := os.getenv("GRIDSMART_CORS_ORIGINS"):
        srv["cors_allowed_origins"] = [o.strip() for o in origins_env.split(",") if o.strip()]
    merged["server"] = srv

    sec = dict(merged.get("security") or {})
    if req_env := os.getenv("GRIDSMART_REQUIRE_API_KEY"):
        sec["require_api_key"] = req_env.strip().lower() in {"1", "true", "yes"}
    if key_env := os.getenv("GRIDSMART_API_KEY"):
        sec["api_key"] = key_env
    merged["security"] = sec
    return merged


def load_api_settings(config_path: str | Path | None = None) -> ApiSettings:
    """Load and validate FastAPI backend configuration."""
    resolved = Path(config_path or os.getenv("GRIDSMART_API_CONFIG") or DEFAULT_API_CONFIG_PATH)
    if not resolved.exists():
        raise ConfigurationError(f"API configuration file not found: {resolved}")

    try:
        raw_content = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Failed to parse API YAML config: {exc}") from exc

    if raw_content is None:
        raw_content = {}
    if not isinstance(raw_content, dict):
        raise ConfigurationError("API configuration root must be a YAML mapping")

    merged = _apply_api_env_overrides(raw_content)
    try:
        settings = ApiSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid API configuration: {exc}") from exc

    if settings.security.require_api_key and (
        settings.security.api_key is None
        or not settings.security.api_key.get_secret_value().strip()
    ):
        raise ConfigurationError(
            "require_api_key=true requires a non-empty GRIDSMART_API_KEY secret"
        )
    return settings
