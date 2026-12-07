"""Unit tests for centralized configuration management."""

from __future__ import annotations

from pathlib import Path

import pytest

from gridsmart.config import Settings, get_settings, load_settings
from gridsmart.exceptions import ConfigurationError


@pytest.mark.unit
def test_load_default_config(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "GRIDSMART_ENV",
        "GRIDSMART_LOG_LEVEL",
        "GRIDSMART_LOG_FORMAT",
        "GRIDSMART_CONFIG_PATH",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = load_settings(Path("configs/base.yaml"), env_file=None)
    assert isinstance(settings, Settings)
    assert settings.app.name == "gridsmart"
    assert settings.app.environment == "development"
    assert settings.domain.forecast_horizon_hours == 24
    assert settings.domain.resolution_minutes == 60
    assert settings.domain.power_unit == "kW"
    assert settings.domain.energy_unit == "kWh"
    assert settings.database.port == 5432


@pytest.mark.unit
def test_env_overrides_yaml_values(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "app:\n  environment: development\nlogging:\n  level: INFO\n  format: json\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GRIDSMART_ENV", "staging")
    monkeypatch.setenv("GRIDSMART_LOG_LEVEL", "debug")
    monkeypatch.setenv("GRIDSMART_LOG_FORMAT", "CONSOLE")
    monkeypatch.setenv("POSTGRES_HOST", "db.internal")
    monkeypatch.setenv("POSTGRES_PORT", "5433")
    monkeypatch.setenv("POSTGRES_DB", "gridsmart_stage")
    monkeypatch.setenv("POSTGRES_USER", "stage_user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "super_secret_pw")

    settings = load_settings(cfg_file, env_file=None)
    assert settings.app.environment == "staging"
    assert settings.logging.level == "DEBUG"
    assert settings.logging.format == "console"
    assert settings.database.host == "db.internal"
    assert settings.database.port == 5433
    assert settings.database.name == "gridsmart_stage"
    assert settings.database.user == "stage_user"
    assert settings.database.password is not None
    assert settings.database.password.get_secret_value() == "super_secret_pw"
    # Ensure secret does not leak in string representations
    assert "super_secret_pw" not in str(settings)
    assert "super_secret_pw" not in repr(settings.database)


@pytest.mark.unit
def test_missing_config_file_raises_error(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.yaml"
    with pytest.raises(ConfigurationError, match="Configuration file not found"):
        load_settings(missing, env_file=None)


@pytest.mark.unit
def test_invalid_yaml_syntax_raises_error(tmp_path: Path) -> None:
    bad_yaml = tmp_path / "broken.yaml"
    bad_yaml.write_text("app:\n  name: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Invalid YAML"):
        load_settings(bad_yaml, env_file=None)


@pytest.mark.unit
def test_non_mapping_yaml_root_raises_error(tmp_path: Path) -> None:
    list_yaml = tmp_path / "list.yaml"
    list_yaml.write_text("- one\n- two\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="must be a mapping"):
        load_settings(list_yaml, env_file=None)


@pytest.mark.unit
def test_empty_yaml_uses_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    empty_yaml = tmp_path / "empty.yaml"
    empty_yaml.write_text("", encoding="utf-8")
    settings = load_settings(empty_yaml, env_file=None)
    assert settings.app.name == "gridsmart"
    assert settings.database.port == 5432


@pytest.mark.unit
@pytest.mark.parametrize("bad_port", ["0", "65536", "not_a_port"])
def test_invalid_port_raises_configuration_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_port: str
) -> None:
    cfg_file = tmp_path / "base.yaml"
    cfg_file.write_text("app:\n  name: gridsmart\n", encoding="utf-8")
    monkeypatch.setenv("POSTGRES_PORT", bad_port)
    with pytest.raises(ConfigurationError, match="Invalid configuration values"):
        load_settings(cfg_file, env_file=None)


@pytest.mark.unit
def test_invalid_log_level_raises_configuration_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_file = tmp_path / "base.yaml"
    cfg_file.write_text("logging:\n  level: TRACE\n", encoding="utf-8")
    monkeypatch.delenv("GRIDSMART_LOG_LEVEL", raising=False)
    with pytest.raises(ConfigurationError, match="Invalid configuration values"):
        load_settings(cfg_file, env_file=None)


@pytest.mark.unit
def test_sqlalchemy_url_builds_expected_driver(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw123")
    settings = load_settings(Path("configs/base.yaml"), env_file=None)
    url = settings.database.sqlalchemy_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.host == settings.database.host
    assert url.port == settings.database.port
    assert url.database == settings.database.name
    assert url.password == "pw123"


@pytest.mark.unit
def test_get_settings_returns_cached_instance() -> None:
    get_settings.cache_clear()
    first = get_settings()
    second = get_settings()
    assert first is second
    get_settings.cache_clear()


@pytest.mark.unit
def test_env_file_loading_and_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "GRIDSMART_ENV",
        "POSTGRES_HOST",
        "POSTGRES_DB",
        "POSTGRES_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)

    cfg_file = tmp_path / "base.yaml"
    cfg_file.write_text(
        "app:\n  environment: development\ndatabase:\n  host: yaml-host\n  name: yaml-db\n",
        encoding="utf-8",
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GRIDSMART_ENV=staging\nPOSTGRES_HOST=dotenv-host\nPOSTGRES_PASSWORD=dotenv_pw\n",
        encoding="utf-8",
    )
    # Process environment variable should take precedence over .env
    monkeypatch.setenv("POSTGRES_HOST", "env-host")

    settings = load_settings(cfg_file, env_file=env_file)
    assert settings.app.environment == "staging"
    assert settings.database.host == "env-host"
    assert settings.database.name == "yaml-db"
    assert settings.database.password is not None
    assert settings.database.password.get_secret_value() == "dotenv_pw"


@pytest.mark.unit
def test_gridsmart_config_path_env_var_missing_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "missing_from_env.yaml"
    monkeypatch.setenv("GRIDSMART_CONFIG_PATH", str(missing))
    with pytest.raises(ConfigurationError, match="Configuration file not found"):
        load_settings(env_file=None)


@pytest.mark.unit
@pytest.mark.parametrize(
    "yaml_body",
    [
        "app:\n  name: ''\n",
        "database:\n  host: ''\n",
        "database:\n  name: ''\n",
        "database:\n  user: ''\n",
    ],
)
def test_empty_mandatory_string_fields_raise_configuration_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, yaml_body: str
) -> None:
    for var in ("POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER"):
        monkeypatch.delenv(var, raising=False)
    cfg_file = tmp_path / "invalid_empty.yaml"
    cfg_file.write_text(yaml_body, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Invalid configuration values"):
        load_settings(cfg_file, env_file=None)
