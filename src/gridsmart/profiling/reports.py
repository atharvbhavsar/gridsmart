"""Machine-readable and markdown report writers for Module 03 profiling."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from gridsmart.logging import get_logger
from gridsmart.profiling.analyzer import ProfilingBundle
from gridsmart.profiling.config import ProfilingSettings

logger = get_logger(__name__)


def write_quality_report_json(
    settings: ProfilingSettings,
    bundle: ProfilingBundle,
    out_path: Path,
) -> Path:
    """Write the complete machine-readable data quality report JSON."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cp = bundle.customer_profile
    selected_cids = cp.loc[cp["selected_for_community"], "customer_id"].tolist()

    payload = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(tz=UTC).isoformat(),
        "overview": bundle.overview.model_dump(),
        "global_statistics": bundle.global_stats.model_dump(),
        "temporal_patterns": bundle.temporal_patterns.model_dump(),
        "dst_analyses": [item.model_dump() for item in bundle.dst_analyses],
        "pattern_changes": bundle.pattern_changes.model_dump(),
        "customer_selection": {
            "rules": settings.customer_selection.model_dump(),
            "rule_pass_counts": bundle.rule_pass_counts,
            "selected_count": len(selected_cids),
            "selected_customer_ids": selected_cids,
        },
    }
    tmp = out_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out_path)
    return out_path


def write_customer_profile_csv(bundle: ProfilingBundle, out_path: Path) -> Path:
    """Write per-customer descriptive statistics and selection flags to CSV."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bundle.customer_profile.to_csv(out_path, index=False)
    return out_path


def write_customer_selection_report_md(
    settings: ProfilingSettings,
    bundle: ProfilingBundle,
    out_path: Path,
) -> Path:
    """Write a transparent markdown report documenting customer selection rules and outcomes."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rules = settings.customer_selection
    cp = bundle.customer_profile
    counts = bundle.rule_pass_counts

    selected_df = cp[cp["selected_for_community"]]
    rejected_df = cp[~cp["selected_for_community"]]

    lines = [
        "# Customer Selection Report — Simulated Community Candidates",
        "",
        f"- **Generated (UTC):** {datetime.now(tz=UTC).isoformat()}",
        f"- **Total Customers Analyzed:** {len(cp)}",
        f"- **Selected Candidates:** {len(selected_df)}",
        f"- **Excluded Customers:** {len(rejected_df)}",
        "",
        "## 1. Transparent Selection Rules",
        "",
        "| Rule | Configured Threshold | Customers Passing |",
        "| :--- | :--- | ---: |",
        (
            f"| Maximum missing value fraction | `<= {rules.max_missing_fraction}` "
            f"| {counts['pass_missing_fraction']} |"
        ),
        (
            f"| Maximum negative reading count | `<= {rules.max_negative_count}` "
            f"| {counts['pass_negative_count']} |"
        ),
        (
            f"| Maximum infinite value count | `<= {rules.max_infinite_count}` "
            f"| {counts['pass_infinite_count']} |"
        ),
        (
            f"| Active start cutoff (`first_nonzero_timestamp`) | "
            f"`<= {rules.max_first_nonzero_timestamp}` | {counts['pass_active_start']} |"
        ),
        (
            f"| Active end cutoff (`last_nonzero_timestamp`) | "
            f"`>= {rules.min_last_nonzero_timestamp}` | {counts['pass_active_end']} |"
        ),
        (
            f"| Active-span zero reading fraction | `<= {rules.max_active_zero_fraction:.2%}` "
            f"| {counts['pass_active_zero_fraction']} |"
        ),
        (
            "| Max consecutive active-span zero intervals | "
            f"`<= {rules.max_consecutive_active_zero_intervals}` (24h) "
            f"| {counts['pass_max_consecutive_zeros']} |"
        ),
        (
            "| Minimum mean and std demand | "
            f"`mean >= {rules.min_mean_kw} kW`, `std >= {rules.min_std_kw} kW` "
            f"| {counts['pass_min_mean_and_std']} |"
        ),
        f"| **All rules combined** | — | **{counts['selected_all_rules']}** |",
        "",
        "## 2. Rationale",
        "",
        (
            "- Many UCI meters (`160` clients) start recording non-zero values on "
            "`2012-01-01` rather than `2011-01-01`. Setting the active start cutoff at "
            "`2012-01-02 00:00:00` captures both `2011`-onboarded and `2012`-onboarded "
            "clients over a complete, uniform multi-year `2012–2014` simulation window "
            "without inventing pre-creation demand."
        ),
        (
            "- Pre-creation leading zeros are distinguished from active-span zeros "
            "(`first_nonzero_timestamp` to `last_nonzero_timestamp`), preventing "
            "late-onboarded clients from being misclassified as having missing data, while "
            "excluding clients with extended mid-series outages or permanent meter shutoff "
            "(e.g., `MT_223`, last active `2012-09-23`)."
        ),
        "",
        "## 3. Selected Community Aggregate Profile",
        "",
    ]

    if not selected_df.empty:
        lines.extend(
            [
                (
                    "- **Sum of Selected Customer Mean Loads:** "
                    f"`{selected_df['mean_kw'].sum():,.2f} kW`"
                ),
                f"- **Median Customer Mean Load:** `{selected_df['mean_kw'].median():,.2f} kW`",
                (
                    "- **Selected Mean Load Range:** "
                    f"`{selected_df['mean_kw'].min():,.2f} kW` to "
                    f"`{selected_df['mean_kw'].max():,.2f} kW`"
                ),
                "",
                "### Selected Customer IDs",
                "",
                ", ".join(f"`{cid}`" for cid in selected_df["customer_id"].tolist()),
                "",
            ]
        )

    lines.extend(["## 4. Excluded Customers Summary", ""])
    if not rejected_df.empty:
        reason_counts = rejected_df["rejection_reasons"].value_counts()
        lines.extend(["| Rejection Reason(s) | Customer Count |", "| :--- | ---: |"])
        for reason, cnt in reason_counts.items():
            lines.append(f"| `{reason}` | {cnt} |")
    else:
        lines.append("No customers were excluded.")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def write_recommended_cleaning_rules_md(
    bundle: ProfilingBundle,
    out_path: Path,
) -> Path:
    """Document empirical findings and recommended Module 04 cleaning rules."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ov = bundle.overview
    dst_rows = bundle.dst_analyses

    lines = [
        "# Recommended Cleaning & Preprocessing Rules (For Module 04)",
        "",
        "These rules are derived directly from Module 03 profiling of the immutable raw dataset.",
        "",
        "## 1. Confirmed Raw Data Integrity",
        "",
        (
            f"- **Dimensions:** `{ov.row_count:,}` rows x `{ov.customer_count}` customer columns "
            f"(`{ov.first_timestamp}` to `{ov.last_timestamp}`)."
        ),
        (
            f"- **Missing / Invalid Values:** `{ov.missing_value_count}` NaNs, "
            f"`{ov.negative_reading_count}` negatives, `{ov.infinite_value_count}` infinities, "
            f"`{ov.missing_timestamp_count}` missing timestamps, "
            f"`{ov.duplicate_timestamp_count}` duplicate timestamps."
        ),
        (
            "- **Rule:** Preserve raw files in `data/raw/` untouched; write all cleaned outputs "
            "solely to `data/interim/` and `data/processed/`."
        ),
        "",
        "## 2. Customer Filtering & Window Alignment",
        "",
        (
            "- **Rule:** Filter to the reproducible candidate set selected in "
            "`customer_selection_report.md` and restrict the primary community modeling horizon "
            "to `2012-01-01 00:00:00`–`2014-12-31 23:45:00` (or `2011–2014` if restricting "
            "strictly to the `2011`-active subset) so pre-creation zero padding never biases "
            "averages or forecast models."
        ),
        "",
        "## 3. Daylight-Saving-Time (DST) Handling",
        "",
        (
            "| Date | Transition | 01:00-01:45 Mean (kW) | Surrounding Mean (kW) | "
            "Ratio | Zero Customers @ 01:15 |"
        ),
        "| :--- | :--- | ---: | ---: | ---: | ---: |",
    ]
    for item in dst_rows:
        ratio_str = f"{item.ratio_to_surrounding:.2f}x" if item.ratio_to_surrounding else "N/A"
        lines.append(
            f"| {item.date} | {item.transition_type} | {item.target_hour_mean_total_kw:,.2f} | "
            f"{item.surrounding_hours_mean_total_kw:,.2f} | {ratio_str} | "
            f"{item.zero_customer_count_at_0115}/{item.total_customers} |"
        )

    spring_ratios = [
        d.ratio_to_surrounding
        for d in dst_rows
        if d.transition_type == "spring_forward"
        and d.date[:4] != "2011"
        and d.ratio_to_surrounding is not None
    ]
    fall_ratios = [
        d.ratio_to_surrounding
        for d in dst_rows
        if d.transition_type == "fall_back"
        and d.date[:4] != "2011"
        and d.ratio_to_surrounding is not None
    ]
    spring_range = (
        f"{min(spring_ratios):.2f}x-{max(spring_ratios):.2f}x" if spring_ratios else "N/A"
    )
    fall_range = f"{min(fall_ratios):.2f}x-{max(fall_ratios):.2f}x" if fall_ratios else "N/A"

    lines.extend(
        [
            "",
            (
                "- **Empirical Finding:** Contrary to the generic UCI note claiming all years "
                "behave identically, **2011** DST dates (`2011-03-27`, `2011-10-30`) show "
                "near-normal load (`0.89x` and `0.91x`), whereas **2012–2014** exhibit severe "
                f"spring-forward zero drops (`{spring_range}`) and fall-back aggregation spikes "
                f"(`{fall_range}`) at `01:00–01:45`."
            ),
            (
                "- **Rule:** Flag documented March `01:00–01:45` zero drops (2012–2014) and "
                "October `01:00–01:45` double-counted intervals (2012–2014) explicitly via audit "
                "flags; apply deterministic linear/adjacent-hour interpolation for March "
                "`01:00–01:45` and `0.5x` de-aggregation (or local-hour splitting) for October "
                "`01:00–01:45` in the processed modeling dataset while preserving raw values "
                "separately."
            ),
            "",
            "## 4. Unit Conversion & Hourly Aggregation",
            "",
            (
                "- **Rule:** Each raw 15-minute value is average power in **kW**. For 1-hour "
                "forecasting resolution:"
            ),
            "  - **Hourly Energy (`kWh`):** `sum(4 intervals in kW) / 4.0`.",
            (
                "  - **Hourly Mean Power (`kW`):** `mean(4 intervals in kW)` (numerically equal "
                "to hourly `kWh` for a 1-hour step!)."
            ),
            (
                "- **Timestamp Alignment:** Note UCI intervals are end-of-interval labels "
                "(`2011-01-01 00:15:00` covers `00:00–00:15`, and `2015-01-01 00:00:00` is the "
                "final interval of `2014-12-31 23:00`). Use `label='left', closed='right'` (or "
                "shift by `-15min` prior to hourly resampling) so `00:15..01:00` maps cleanly to "
                "hour `00:00`."
            ),
            "",
            "## 5. Extreme Readings & Outliers",
            "",
            (
                "- **Rule:** Do **not** clip or remove high-load readings blindly. Large "
                "commercial/industrial meters (`MT_362`, `MT_370`, etc.) naturally exhibit high kW "
                "peaks. Distinguish genuine meter-scale regime shifts or March/October DST "
                "artifacts from legitimate load peaks."
            ),
        ]
    )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
