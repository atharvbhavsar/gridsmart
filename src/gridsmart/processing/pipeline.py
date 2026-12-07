"""End-to-end orchestrator for Module 04 data cleaning and validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from gridsmart.logging import get_logger
from gridsmart.processing.cleaner import CleaningArtifacts, run_cleaning_pipeline
from gridsmart.processing.config import CleaningSettings
from gridsmart.processing.reports import save_cleaning_outputs
from gridsmart.processing.validation import validate_cleaned_artifacts

logger = get_logger(__name__)


@dataclass(frozen=True)
class CleaningExecutionResult:
    """Combined validated cleaning artifacts and persisted file paths."""

    artifacts: CleaningArtifacts
    output_paths: dict[str, Path]


def execute_cleaning_and_validation(settings: CleaningSettings) -> CleaningExecutionResult:
    """Run causal cleaning, validate strict invariants, and persist interim datasets + reports."""
    artifacts = run_cleaning_pipeline(settings)
    validate_cleaned_artifacts(
        artifacts,
        expected_sampling_minutes=settings.input.sampling_minutes,
        allow_missing_timestamps=(settings.policies.missing_timestamp_policy == "quarantine_only"),
    )
    output_paths = save_cleaning_outputs(settings, artifacts)
    logger.info(
        "Module 04 cleaning and validation completed",
        extra={
            "accepted_rows": artifacts.reconciliation.final_accepted_rows,
            "customers": artifacts.reconciliation.selected_customers_count,
            "corrected_cells": artifacts.reconciliation.corrected_cells_count,
            "flagged_spikes": artifacts.reconciliation.flagged_spike_cells_count,
            "quarantined_rows": artifacts.reconciliation.quarantined_unimputable_rows,
        },
    )
    return CleaningExecutionResult(artifacts=artifacts, output_paths=output_paths)
