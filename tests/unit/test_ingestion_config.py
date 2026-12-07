"""Unit tests for Module 02 ingestion configuration."""

from __future__ import annotations

from pathlib import Path

import pytest

from gridsmart.exceptions import ConfigurationError
from gridsmart.ingestion.config import load_ingestion_settings


@pytest.mark.unit
def test_load_default_ingestion_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "GRIDSMART_INGESTION_CONFIG_PATH",
        "GRIDSMART_RAW_DIR",
        "GRIDSMART_INGESTION_LOG_FILE",
        "GRIDSMART_DOWNLOAD_TIMEOUT",
        "GRIDSMART_DATASET_URL",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = load_ingestion_settings(Path("configs/ingestion.yaml"))
    assert settings.dataset.uci_id == 321
    assert settings.dataset.raw_filename == "LD2011_2014.txt"
    assert settings.format.delimiter == ";"
    assert settings.format.decimal_separator == ","
    assert settings.format.measurement_unit == "kW"
    assert settings.format.kwh_conversion_divisor == 4.0
    assert settings.format.expected_customers == 370
    assert settings.format.expected_rows == 140256


@pytest.mark.unit
def test_ingestion_env_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    custom_raw = tmp_path / "custom_raw"
    monkeypatch.setenv("GRIDSMART_RAW_DIR", str(custom_raw))
    monkeypatch.setenv("GRIDSMART_DOWNLOAD_TIMEOUT", "15")
    monkeypatch.setenv("GRIDSMART_DATASET_URL", "https://example.com/custom.zip")

    settings = load_ingestion_settings(Path("configs/ingestion.yaml"))
    assert settings.paths.raw_dir == custom_raw
    assert settings.download.timeout_seconds == 15
    assert settings.dataset.archive_url == "https://example.com/custom.zip"


@pytest.mark.unit
def test_missing_ingestion_config_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="Ingestion configuration file not found"):
        load_ingestion_settings(tmp_path / "missing.yaml")


@pytest.mark.unit
def test_invalid_ingestion_yaml_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("dataset:\n  uci_id: [broken", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Invalid YAML"):
        load_ingestion_settings(bad)


@pytest.mark.unit
def test_invalid_ingestion_values_raise(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text("dataset:\n  uci_id: 0\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Invalid ingestion configuration values"):
        load_ingestion_settings(invalid)
