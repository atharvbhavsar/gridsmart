"""Unit tests for repository ignore rules and environment check CLI."""

from __future__ import annotations

import shutil
import socket
import subprocess
from pathlib import Path

import pytest
from scripts.check_env import main as check_env_main


@pytest.mark.unit
def test_check_env_skip_db_succeeds() -> None:
    exit_code = check_env_main(["--skip-db"])
    assert exit_code == 0


@pytest.mark.unit
def test_check_env_missing_config_returns_exit_code_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GRIDSMART_CONFIG_PATH", str(tmp_path / "missing.yaml"))
    exit_code = check_env_main(["--skip-db"])
    assert exit_code == 1


@pytest.mark.unit
def test_check_env_unreachable_db_returns_exit_code_2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        unused_port = int(sock.getsockname()[1])

    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_PORT", str(unused_port))
    exit_code = check_env_main([])
    assert exit_code == 2


@pytest.mark.unit
@pytest.mark.parametrize(
    "ignored_path",
    [
        ".env",
        ".env.local",
        "data/raw/LD2011_2014.txt",
        "data/interim/cleaned.parquet",
        "data/processed/features.csv",
        "models/xgboost.pkl",
    ],
)
def test_sensitive_and_data_paths_are_gitignored(ignored_path: str) -> None:
    git_exe = shutil.which("git")
    assert git_exe is not None
    result = subprocess.run(  # noqa: S603
        [git_exe, "check-ignore", "-q", ignored_path],
        check=False,
    )
    assert result.returncode == 0, f"Expected {ignored_path} to be gitignored"


@pytest.mark.unit
@pytest.mark.parametrize(
    "tracked_template",
    [
        ".env.example",
        "data/raw/.gitkeep",
        "configs/base.yaml",
    ],
)
def test_template_files_are_not_gitignored(tracked_template: str) -> None:
    git_exe = shutil.which("git")
    assert git_exe is not None
    result = subprocess.run(  # noqa: S603
        [git_exe, "check-ignore", "-q", tracked_template],
        check=False,
    )
    assert result.returncode != 0, f"Expected {tracked_template} NOT to be gitignored"
