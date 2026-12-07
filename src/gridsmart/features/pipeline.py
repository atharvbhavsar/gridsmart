"""End-to-end Module 06 feature engineering pipeline and reporting."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from gridsmart.features.builder import (
    FeatureBuildStats,
    build_feature_dataframe,
    fit_training_statistics,
    split_chronological,
    summarize_split,
    validate_feature_frame,
)
from gridsmart.features.config import FeatureSettings
from gridsmart.features.schema import FeatureSchema, SplitBoundaryInfo
from gridsmart.ingestion.manifest import compute_sha256
from gridsmart.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class FeaturePipelineResult:
    """Artifacts and summary metadata produced by Module 06 feature engineering."""

    train_df: pd.DataFrame
    validation_df: pd.DataFrame
    test_df: pd.DataFrame
    schema: FeatureSchema
    build_stats: FeatureBuildStats
    splits: list[SplitBoundaryInfo]
    output_paths: dict[str, Path]


def run_feature_pipeline(settings: FeatureSettings) -> FeaturePipelineResult:
    """Load processed hourly data, build causal features, split 70/15/15, and persist."""
    hourly_path = settings.input.hourly_parquet
    if not hourly_path.exists():
        raise FileNotFoundError(f"Hourly processed Parquet not found: {hourly_path}")

    hourly_df = pd.read_parquet(hourly_path)
    feature_df, schema, build_stats = build_feature_dataframe(
        hourly_df, settings, drop_insufficient_history=True
    )
    validate_feature_frame(feature_df, schema, require_valid_target=True)

    train_df, val_df, test_df = split_chronological(
        feature_df,
        settings.split,
        timestamp_col=schema.timestamp_column,
    )
    for split_df in (train_df, val_df, test_df):
        validate_feature_frame(split_df, schema, require_valid_target=True)

    # Fit scaling parameters STRICTLY on training data
    train_stats = fit_training_statistics(train_df, schema.features)
    schema = schema.model_copy(update={"training_feature_stats": train_stats})

    win_h = settings.split.evaluation_window_hours
    splits = [
        summarize_split(
            "train",
            train_df,
            timestamp_col=schema.timestamp_column,
            target_col=schema.target_column,
            window_hours=win_h,
            held_out=False,
        ),
        summarize_split(
            "validation",
            val_df,
            timestamp_col=schema.timestamp_column,
            target_col=schema.target_column,
            window_hours=win_h,
            held_out=False,
        ),
        summarize_split(
            "test",
            test_df,
            timestamp_col=schema.timestamp_column,
            target_col=schema.target_column,
            window_hours=win_h,
            held_out=True,
        ),
    ]

    settings.outputs.processed_dir.mkdir(parents=True, exist_ok=True)
    settings.outputs.report_dir.mkdir(parents=True, exist_ok=True)

    train_path = settings.outputs.train_path
    val_path = settings.outputs.validation_path
    test_path = settings.outputs.test_path
    schema_path = settings.outputs.schema_json_path
    report_json_path = settings.outputs.report_json_path
    report_md_path = settings.outputs.report_md_path

    train_df.to_parquet(train_path, index=False)
    val_df.to_parquet(val_path, index=False)
    test_df.to_parquet(test_path, index=False)

    tmp_schema = schema_path.with_suffix(".json.tmp")
    tmp_schema.write_text(schema.model_dump_json(indent=2) + "\n", encoding="utf-8")
    tmp_schema.replace(schema_path)

    source_sha = compute_sha256(hourly_path)
    now_iso = datetime.now(tz=UTC).isoformat()
    report_payload = {
        "schema_version": "1.0",
        "generated_at_utc": now_iso,
        "dataset_id": settings.dataset.dataset_id,
        "feature_version": settings.dataset.feature_version,
        "source_hourly_parquet": hourly_path.as_posix(),
        "source_hourly_sha256": source_sha,
        "build_stats": {
            "input_rows": build_stats.input_rows,
            "dropped_insufficient_history_rows": build_stats.dropped_insufficient_history_rows,
            "dropped_timestamps_start": build_stats.dropped_timestamps_start,
            "dropped_timestamps_end": build_stats.dropped_timestamps_end,
            "retained_rows": build_stats.retained_rows,
            "feature_count": build_stats.feature_count,
        },
        "split_ratios": settings.split.model_dump(),
        "splits": [s.model_dump() for s in splits],
        "outputs": {
            "train_parquet": {
                "path": train_path.as_posix(),
                "sha256": compute_sha256(train_path),
            },
            "validation_parquet": {
                "path": val_path.as_posix(),
                "sha256": compute_sha256(val_path),
            },
            "test_parquet": {
                "path": test_path.as_posix(),
                "sha256": compute_sha256(test_path),
            },
            "feature_schema_json": schema_path.as_posix(),
        },
        "exogenous_features_note": (
            "No weather, holiday, or occupancy features were included because no trustworthy "
            "aligned external source is present for the UCI Portuguese meters."
        ),
    }
    tmp_rep = report_json_path.with_suffix(".json.tmp")
    tmp_rep.write_text(json.dumps(report_payload, indent=2) + "\n", encoding="utf-8")
    tmp_rep.replace(report_json_path)

    md_lines = [
        "# Feature Engineering Report — Module 06",
        "",
        f"- **Generated (UTC):** {now_iso}",
        (
            f"- **Dataset ID:** `{settings.dataset.dataset_id}` | "
            f"**Feature Version:** `{settings.dataset.feature_version}`"
        ),
        f"- **Target Variable:** `{schema.target_column}` (`{schema.target_unit}`)",
        f"- **Total Engineered Features:** `{build_stats.feature_count}`",
        (
            "- **Warm-up / Insufficient History Dropped:** "
            f"`{build_stats.dropped_insufficient_history_rows}` rows "
            f"(`{build_stats.dropped_timestamps_start}` to `{build_stats.dropped_timestamps_end}`)"
        ),
        f"- **Retained Feature Rows:** `{build_stats.retained_rows:,}`",
        (
            "- **Exogenous Features:** None added (no verified aligned "
            "weather/holiday/occupancy dataset)."
        ),
        "",
        "## 1. Chronological Splits (70 / 15 / 15)",
        "",
        (
            "| Split | Rows | Complete 24h Windows | Start Timestamp | End Timestamp "
            "| Mean Target (kW) | Max Target (kW) |"
        ),
        "| :--- | ---: | ---: | :--- | :--- | ---: | ---: |",
    ]
    for s in splits:
        md_lines.append(
            f"| {s.split_name} | {s.row_count:,} | {s.complete_24h_windows:,} "
            f"| {s.start_timestamp} | {s.end_timestamp} "
            f"| {s.target_mean_kw:,.2f} | {s.target_max_kw:,.2f} |"
        )

    md_lines.extend(
        [
            "",
            "## 2. Feature Data Dictionary",
            "",
            "| Feature | Category | Dtype | Unit | Lookback (h) | Description |",
            "| :--- | :--- | :--- | :--- | ---: | :--- |",
        ]
    )
    for spec in schema.features:
        md_lines.append(
            f"| `{spec.name}` | {spec.category} | `{spec.dtype}` | {spec.unit} "
            f"| {spec.lookback_hours} | {spec.description} |"
        )

    report_md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    logger.info(
        "Module 06 feature engineering completed",
        extra={
            "feature_count": build_stats.feature_count,
            "train_rows": len(train_df),
            "validation_rows": len(val_df),
            "test_rows": len(test_df),
        },
    )

    return FeaturePipelineResult(
        train_df=train_df,
        validation_df=val_df,
        test_df=test_df,
        schema=schema,
        build_stats=build_stats,
        splits=splits,
        output_paths={
            "train_parquet": train_path,
            "validation_parquet": val_path,
            "test_parquet": test_path,
            "feature_schema": schema_path,
            "report_json": report_json_path,
            "report_md": report_md_path,
        },
    )
