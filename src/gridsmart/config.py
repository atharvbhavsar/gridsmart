"""Centralized configuration management for GridSmart."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, SecretStr, ValidationError, field_validator
from sqlalchemy.engine import URL

from gridsmart.exceptions import ConfigurationError

DEFAULT_CONFIG_PATH = Path("configs/base.yaml")


class AppConfig(BaseModel):
    """Core application metadata and runtime environment."""

    name: str = Field(default="gridsmart", min_length=1)
    version: str = Field(default="0.1.0", min_length=1)
    environment: Literal["development", "test", "staging", "production"] = "development"


class PathsConfig(BaseModel):
    """Project directory paths."""

    data_raw: Path = Path("data/raw")
    data_interim: Path = Path("data/interim")
    data_processed: Path = Path("data/processed")
    data_simulation: Path = Path("data/simulation")
    models: Path = Path("models")
    reports: Path = Path("reports")


class LoggingConfig(BaseModel):
    """Structured logging configuration."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    format: Literal["json", "console"] = "json"
    include_timestamp: bool = True

    @field_validator("level", mode="before")
    @classmethod
    def _normalize_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("format", mode="before")
    @classmethod
    def _normalize_format(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class DatabaseConfig(BaseModel):
    """PostgreSQL database connection parameters."""

    host: str = Field(default="localhost", min_length=1)
    port: int = Field(default=5432, ge=1, le=65535)
    name: str = Field(default="gridsmart", min_length=1)
    user: str = Field(default="gridsmart", min_length=1)
    password: SecretStr | None = None
    pool_size: int = Field(default=5, ge=1, le=100)
    max_overflow: int = Field(default=10, ge=0, le=100)
    echo: bool = False

    def sqlalchemy_url(self) -> URL:
        """Build a SQLAlchemy connection URL without exposing secrets in logs."""
        password_value = self.password.get_secret_value() if self.password else None
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.user,
            password=password_value,
            host=self.host,
            port=self.port,
            database=self.name,
        )


class DomainConfig(BaseModel):
    """Fixed domain invariants for forecasting and optimization."""

    forecast_horizon_hours: int = Field(default=24, ge=1)
    resolution_minutes: int = Field(default=60, ge=1)
    power_unit: Literal["kW"] = "kW"
    energy_unit: Literal["kWh"] = "kWh"


class Settings(BaseModel):
    """Top-level validated GridSmart configuration."""

    app: AppConfig = Field(default_factory=AppConfig)
    paths: PathsConfig = Field(default_factory=PathsConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    domain: DomainConfig = Field(default_factory=DomainConfig)


def _load_yaml_file(path: Path) -> dict[str, Any]:
    """Read a YAML configuration file into a dictionary."""
    if not path.exists():
        raise ConfigurationError(f"Configuration file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in configuration file {path}: {exc}") from exc
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigurationError(f"Configuration root in {path} must be a mapping")
    return raw


def _apply_env_overrides(data: dict[str, Any]) -> dict[str, Any]:
    """Overlay supported environment variables onto loaded configuration data."""
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in data.items()
    }

    app_cfg = dict(merged.get("app") or {})
    if env := os.getenv("GRIDSMART_ENV"):
        app_cfg["environment"] = env
    merged["app"] = app_cfg

    logging_cfg = dict(merged.get("logging") or {})
    if level := os.getenv("GRIDSMART_LOG_LEVEL"):
        logging_cfg["level"] = level
    if log_format := os.getenv("GRIDSMART_LOG_FORMAT"):
        logging_cfg["format"] = log_format
    merged["logging"] = logging_cfg

    db_cfg = dict(merged.get("database") or {})
    if host := os.getenv("POSTGRES_HOST"):
        db_cfg["host"] = host
    if port := os.getenv("POSTGRES_PORT"):
        db_cfg["port"] = port
    if db_name := os.getenv("POSTGRES_DB"):
        db_cfg["name"] = db_name
    if user := os.getenv("POSTGRES_USER"):
        db_cfg["user"] = user
    if password := os.getenv("POSTGRES_PASSWORD"):
        db_cfg["password"] = password
    merged["database"] = db_cfg

    return merged


def load_settings(
    config_path: str | Path | None = None,
    *,
    env_file: str | Path | None = ".env",
    override_env: bool = False,
) -> Settings:
    """Load, merge, and validate GridSmart configuration.

    Environment variables take precedence over YAML file values.
    """
    if env_file is not None:
        env_path = Path(env_file)
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=override_env)

    resolved_path = Path(config_path or os.getenv("GRIDSMART_CONFIG_PATH") or DEFAULT_CONFIG_PATH)
    yaml_data = _load_yaml_file(resolved_path)
    merged_data = _apply_env_overrides(yaml_data)

    try:
        return Settings.model_validate(merged_data)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid configuration values: {exc}") from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings for the current process."""
    return load_settings()
