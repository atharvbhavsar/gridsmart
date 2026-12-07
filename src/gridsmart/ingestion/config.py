"""Ingestion configuration loading and validation for GridSmart."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError

from gridsmart.exceptions import ConfigurationError

DEFAULT_INGESTION_CONFIG_PATH = Path("configs/ingestion.yaml")


class DatasetSourceConfig(BaseModel):
    """Official dataset metadata and download URLs."""

    name: str = Field(min_length=1)
    uci_id: int = Field(ge=1)
    doi: str = Field(min_length=1)
    source_page_url: str = Field(min_length=1)
    api_metadata_url: str = Field(min_length=1)
    archive_url: str = Field(min_length=1)
    archive_filename: str = Field(min_length=1)
    raw_filename: str = Field(min_length=1)
    creators: list[str] = Field(default_factory=list)
    last_updated: str = Field(min_length=1)


class DownloadConfig(BaseModel):
    """HTTP download, retry, and archive safety settings."""

    timeout_seconds: int = Field(default=60, ge=1, le=600)
    max_retries: int = Field(default=3, ge=0, le=10)
    backoff_seconds: float = Field(default=2.0, ge=0.0, le=60.0)
    chunk_size_bytes: int = Field(default=1_048_576, ge=1024)
    max_uncompressed_bytes: int = Field(default=1_073_741_824, ge=1024)
    user_agent: str = Field(default="GridSmart-Ingestion/0.1.0", min_length=1)


class IngestionPathsConfig(BaseModel):
    """Filesystem locations for raw files, manifests, and ingestion logs."""

    raw_dir: Path = Path("data/raw")
    manifest_filename: str = Field(default="manifest.json", min_length=1)
    checksum_filename: str = Field(default="SHA256SUMS.txt", min_length=1)
    log_file: Path = Path("logs/ingestion.jsonl")

    @property
    def manifest_path(self) -> Path:
        return self.raw_dir / self.manifest_filename

    @property
    def checksum_path(self) -> Path:
        return self.raw_dir / self.checksum_filename


class DatasetFormatConfig(BaseModel):
    """Documented format specification for raw dataset parsing."""

    file_format: str = Field(min_length=1)
    encoding: str = Field(default="utf-8", min_length=1)
    delimiter: str = Field(default=";", min_length=1, max_length=1)
    quotechar: str = Field(default='"', min_length=1, max_length=1)
    decimal_separator: str = Field(default=",", min_length=1, max_length=1)
    timestamp_format: str = Field(default="%Y-%m-%d %H:%M:%S", min_length=1)
    timezone: str = Field(default="Europe/Lisbon", min_length=1)
    measurement_unit: str = Field(default="kW", min_length=1)
    kwh_conversion_divisor: float = Field(default=4.0, gt=0.0)
    sampling_interval_minutes: int = Field(default=15, ge=1)
    expected_customers: int = Field(default=370, ge=1)
    expected_rows: int = Field(default=140256, ge=1)
    dst_convention: str = Field(min_length=1)
    missing_values_note: str = Field(min_length=1)
    pre_creation_zeros_note: str = Field(min_length=1)


class ParserConfig(BaseModel):
    """Streaming parser tuning and validation behavior."""

    chunk_size_rows: int = Field(default=10_000, ge=1)
    strict: bool = True
    max_reported_errors: int = Field(default=100, ge=1)


class IngestionSettings(BaseModel):
    """Top-level validated ingestion configuration."""

    dataset: DatasetSourceConfig
    download: DownloadConfig = Field(default_factory=DownloadConfig)
    paths: IngestionPathsConfig = Field(default_factory=IngestionPathsConfig)
    format: DatasetFormatConfig
    parser: ParserConfig = Field(default_factory=ParserConfig)


def _apply_ingestion_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {
        key: dict(value) if isinstance(value, dict) else value for key, value in raw.items()
    }
    paths_cfg = dict(merged.get("paths") or {})
    if raw_dir := os.getenv("GRIDSMART_RAW_DIR"):
        paths_cfg["raw_dir"] = raw_dir
    if log_file := os.getenv("GRIDSMART_INGESTION_LOG_FILE"):
        paths_cfg["log_file"] = log_file
    merged["paths"] = paths_cfg

    dl_cfg = dict(merged.get("download") or {})
    if timeout := os.getenv("GRIDSMART_DOWNLOAD_TIMEOUT"):
        dl_cfg["timeout_seconds"] = timeout
    merged["download"] = dl_cfg

    ds_cfg = dict(merged.get("dataset") or {})
    if archive_url := os.getenv("GRIDSMART_DATASET_URL"):
        ds_cfg["archive_url"] = archive_url
    merged["dataset"] = ds_cfg
    return merged


def load_ingestion_settings(config_path: str | Path | None = None) -> IngestionSettings:
    """Load and validate ingestion configuration from YAML and environment overrides."""
    resolved = Path(
        config_path or os.getenv("GRIDSMART_INGESTION_CONFIG_PATH") or DEFAULT_INGESTION_CONFIG_PATH
    )
    if not resolved.exists():
        raise ConfigurationError(f"Ingestion configuration file not found: {resolved}")
    try:
        raw = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in ingestion config {resolved}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigurationError(f"Ingestion configuration root in {resolved} must be a mapping")

    merged = _apply_ingestion_env_overrides(raw)
    try:
        return IngestionSettings.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid ingestion configuration values: {exc}") from exc
