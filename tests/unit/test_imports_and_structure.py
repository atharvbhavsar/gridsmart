"""Tests verifying repository layout and package imports."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

REQUIRED_DIRECTORIES = [
    "data/raw",
    "data/interim",
    "data/processed",
    "data/simulation",
    "configs",
    "notebooks",
    "src/gridsmart/ingestion",
    "src/gridsmart/profiling",
    "src/gridsmart/processing",
    "src/gridsmart/features",
    "src/gridsmart/forecasting",
    "src/gridsmart/optimization",
    "backend",
    "frontend",
    "database",
    "models",
    "tests/unit",
    "tests/integration",
    "tests/e2e",
    "reports",
    "reports/testing",
    "scripts",
]

REQUIRED_MODULES = [
    "gridsmart",
    "gridsmart.config",
    "gridsmart.db",
    "gridsmart.exceptions",
    "gridsmart.logging",
    "gridsmart.ingestion",
    "gridsmart.profiling",
    "gridsmart.processing",
    "gridsmart.features",
    "gridsmart.forecasting",
    "gridsmart.optimization",
]


@pytest.mark.unit
@pytest.mark.parametrize("rel_path", REQUIRED_DIRECTORIES)
def test_required_directory_exists(rel_path: str) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    target = repo_root / rel_path
    assert target.is_dir(), f"Missing required directory: {rel_path}"


@pytest.mark.unit
@pytest.mark.parametrize("module_name", REQUIRED_MODULES)
def test_module_imports_cleanly(module_name: str) -> None:
    module = importlib.import_module(module_name)
    assert module is not None
