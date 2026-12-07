"""Orchestrator for Module 03 data profiling and EDA report generation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from gridsmart.logging import get_logger
from gridsmart.profiling.analyzer import ProfilingBundle, load_raw_dataframe, run_profiling_analysis
from gridsmart.profiling.config import ProfilingSettings
from gridsmart.profiling.reports import (
    write_customer_profile_csv,
    write_customer_selection_report_md,
    write_quality_report_json,
    write_recommended_cleaning_rules_md,
)
from gridsmart.profiling.visualizations import generate_all_figures

logger = get_logger(__name__)


@dataclass(frozen=True)
class ProfilingRunResult:
    """Artifacts and bundle produced by running the profiling pipeline."""

    bundle: ProfilingBundle
    quality_report_path: Path
    customer_profile_path: Path
    customer_selection_path: Path
    cleaning_rules_path: Path
    figure_paths: list[Path]


def run_profiling_pipeline(settings: ProfilingSettings) -> ProfilingRunResult:
    """Execute complete read-only profiling, visualization, and report generation."""
    df = load_raw_dataframe(settings.input)
    df.attrs["source_path"] = settings.input.raw_file.as_posix()

    bundle = run_profiling_analysis(
        df,
        settings.customer_selection,
        extreme_iqr_multiplier=settings.extreme_iqr_multiplier,
        sampling_minutes=settings.input.sampling_minutes,
    )

    quality_path = write_quality_report_json(settings, bundle, settings.outputs.quality_report_path)
    profile_path = write_customer_profile_csv(bundle, settings.outputs.customer_profile_path)
    selection_path = write_customer_selection_report_md(
        settings, bundle, settings.outputs.customer_selection_path
    )
    cleaning_path = write_recommended_cleaning_rules_md(
        bundle, settings.outputs.cleaning_rules_path
    )
    figures = generate_all_figures(df, bundle, settings.outputs.figures_dir)

    logger.info(
        "Module 03 profiling pipeline completed",
        extra={
            "rows": bundle.overview.row_count,
            "customers": bundle.overview.customer_count,
            "selected_customers": bundle.rule_pass_counts["selected_all_rules"],
            "quality_report": str(quality_path),
            "figures_count": len(figures),
        },
    )
    return ProfilingRunResult(
        bundle=bundle,
        quality_report_path=quality_path,
        customer_profile_path=profile_path,
        customer_selection_path=selection_path,
        cleaning_rules_path=cleaning_path,
        figure_paths=figures,
    )
