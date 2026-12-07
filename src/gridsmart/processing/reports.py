"""Before-and-after cleaning quality reports and Parquet output persistence."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from gridsmart.processing.cleaner import CleaningArtifacts
from gridsmart.processing.config import CleaningSettings


def save_cleaning_outputs(
    settings: CleaningSettings,
    artifacts: CleaningArtifacts,
) -> dict[str, Path]:
    """Persist cleaned dataset, rejected dataset, operation log, and JSON/MD quality reports."""
    interim_dir = settings.outputs.interim_dir
    report_dir = settings.outputs.report_dir
    interim_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    cleaned_path = settings.outputs.cleaned_path
    rejected_path = settings.outputs.rejected_path
    ops_log_path = settings.outputs.operations_log_path
    quality_json_path = settings.outputs.quality_report_path
    quality_md_path = settings.outputs.quality_summary_path

    artifacts.cleaned_df.to_parquet(cleaned_path, index=True)
    artifacts.rejected_df.to_parquet(rejected_path, index=False)
    artifacts.operations_df.to_parquet(ops_log_path, index=False)

    payload = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(tz=UTC).isoformat(),
        "configuration": {
            "window": settings.window.model_dump(),
            "policies": settings.policies.model_dump(),
            "dst": settings.dst.model_dump(),
            "spike_detection": settings.spike_detection.model_dump(),
        },
        "before_cleaning": artifacts.before_snapshot.model_dump(),
        "after_cleaning": artifacts.after_snapshot.model_dump(),
        "reconciliation": artifacts.reconciliation.model_dump(),
        "operations_breakdown": (
            artifacts.operations_df["operation_type"].value_counts().to_dict()
            if not artifacts.operations_df.empty
            else {}
        ),
    }
    tmp_json = quality_json_path.with_suffix(".json.tmp")
    tmp_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp_json.replace(quality_json_path)

    b = artifacts.before_snapshot
    a = artifacts.after_snapshot
    r = artifacts.reconciliation
    md_lines = [
        "# Before-and-After Data Quality Report — Module 04",
        "",
        f"- **Generated (UTC):** {payload['generated_at_utc']}",
        (
            f"- **Analysis Window:** `{settings.window.start_timestamp}` to "
            f"`{settings.window.end_timestamp}`"
        ),
        f"- **Training Cutoff for Threshold Fitting:** `<= {settings.window.train_end_timestamp}`",
        "",
        "## 1. Before vs After Cleaning Metrics",
        "",
        "| Metric | Before Cleaning (Target Window) | After Cleaning |",
        "| :--- | ---: | ---: |",
        f"| Row count | {b.row_count:,} | {a.row_count:,} |",
        f"| Customer columns | {b.customer_count} | {a.customer_count} |",
        f"| Missing timestamps | {b.missing_timestamp_count:,} | {a.missing_timestamp_count:,} |",
        (
            f"| Duplicate timestamps | {b.duplicate_timestamp_count:,} "
            f"| {a.duplicate_timestamp_count:,} |"
        ),
        f"| Missing values (NaN) | {b.missing_value_count:,} | {a.missing_value_count:,} |",
        f"| Negative values | {b.negative_value_count:,} | {a.negative_value_count:,} |",
        f"| Infinite values | {b.infinite_value_count:,} | {a.infinite_value_count:,} |",
        f"| Zero values | {b.zero_value_count:,} | {a.zero_value_count:,} |",
        f"| Aggregate mean load (kW) | {b.total_load_mean_kw:,.2f} | {a.total_load_mean_kw:,.2f} |",
        f"| Aggregate peak load (kW) | {b.total_load_max_kw:,.2f} | {a.total_load_max_kw:,.2f} |",
        "",
        "## 2. Record & Cell Reconciliation",
        "",
        f"- **Raw rows total:** `{r.raw_rows_total:,}`",
        (
            f"- **Pre-window rows excluded (`< {settings.window.start_timestamp}`):** "
            f"`{r.pre_window_excluded_rows:,}`"
        ),
        (
            f"- **Post-window rows excluded (`> {settings.window.end_timestamp}`):** "
            f"`{r.post_window_excluded_rows:,}`"
        ),
        f"- **Invalid timestamp rows quarantined:** `{r.invalid_timestamp_rows_quarantined:,}`",
        f"- **Duplicate rows removed:** `{r.duplicate_rows_removed:,}`",
        f"- **Unimputable rows quarantined:** `{r.quarantined_unimputable_rows:,}`",
        f"- **Reindexed missing timestamp rows added:** `{r.reindexed_missing_rows_added:,}`",
        f"- **Final accepted rows:** `{r.final_accepted_rows:,}`",
        (
            f"- **Raw customers total:** `{r.raw_customers_total}` "
            f"(`{r.selected_customers_count}` selected + "
            f"`{r.excluded_customers_count}` excluded)"
        ),
        (
            f"- **Corrected cells:** `{r.corrected_cells_count:,}` "
            f"(`{r.imputed_cells_count:,}` causally imputed, "
            f"`{r.dst_adjusted_cells_count:,}` DST-adjusted)"
        ),
        (
            "- **Suspicious spike cells flagged (peaks preserved):** "
            f"`{r.flagged_spike_cells_count:,}`"
        ),
        "",
        "## 3. Operations Breakdown",
        "",
    ]
    if payload["operations_breakdown"]:
        md_lines.extend(["| Operation Type | Count |", "| :--- | ---: |"])
        for op_type, cnt in sorted(payload["operations_breakdown"].items()):
            md_lines.append(f"| `{op_type}` | {cnt:,} |")
    else:
        md_lines.append("No cleaning modifications or flags recorded.")

    quality_md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    return {
        "cleaned_path": cleaned_path,
        "rejected_path": rejected_path,
        "operations_log_path": ops_log_path,
        "quality_report_path": quality_json_path,
        "quality_summary_path": quality_md_path,
    }
