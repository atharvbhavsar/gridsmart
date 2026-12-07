"""Core causal data cleaning, DST handling, spike flagging, and audit logging."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel

from gridsmart.exceptions import ProcessingError
from gridsmart.logging import get_logger
from gridsmart.processing.config import CleaningInputConfig, CleaningSettings

logger = get_logger(__name__)

AUDIT_COLUMNS = (
    "audit_imputed_count",
    "audit_dst_adjusted",
    "audit_suspicious_spike_count",
)


class QualitySnapshot(BaseModel):
    """Dataset quality metrics captured before or after cleaning."""

    row_count: int
    customer_count: int
    missing_timestamp_count: int
    duplicate_timestamp_count: int
    missing_value_count: int
    negative_value_count: int
    infinite_value_count: int
    zero_value_count: int
    total_load_mean_kw: float
    total_load_max_kw: float


class ReconciliationSummary(BaseModel):
    """Exact accounting tying raw records to accepted, corrected, and rejected records."""

    raw_rows_total: int
    raw_customers_total: int
    selected_customers_count: int
    excluded_customers_count: int
    pre_window_excluded_rows: int
    post_window_excluded_rows: int
    invalid_timestamp_rows_quarantined: int
    duplicate_rows_removed: int
    quarantined_unimputable_rows: int
    accepted_existing_rows: int
    reindexed_missing_rows_added: int
    final_accepted_rows: int
    total_target_cells: int
    corrected_cells_count: int
    imputed_cells_count: int
    dst_adjusted_cells_count: int
    flagged_spike_cells_count: int
    unchanged_valid_cells_count: int


@dataclass
class CleaningArtifacts:
    """In-memory outputs of the cleaning pipeline."""

    cleaned_df: pd.DataFrame
    customer_columns: list[str]
    rejected_df: pd.DataFrame
    operations_df: pd.DataFrame
    before_snapshot: QualitySnapshot
    after_snapshot: QualitySnapshot
    reconciliation: ReconciliationSummary
    spike_thresholds: dict[str, float]


def load_selected_customer_ids(customer_profile_path: Path) -> list[str]:
    """Load approved community customer identifiers from Module 03 profiling output."""
    if not customer_profile_path.exists():
        raise FileNotFoundError(
            f"Customer profile file not found: {customer_profile_path}. Run Module 03 first."
        )
    profile_df = pd.read_csv(customer_profile_path)
    if (
        "customer_id" not in profile_df.columns
        or "selected_for_community" not in profile_df.columns
    ):
        raise ProcessingError(f"Customer profile {customer_profile_path} missing required columns")
    selected = profile_df.loc[profile_df["selected_for_community"].astype(bool), "customer_id"]
    customer_ids = [str(cid).strip() for cid in selected.tolist()]
    if not customer_ids:
        raise ProcessingError("No customers marked selected_for_community=True")
    return customer_ids


def load_raw_for_cleaning(
    input_cfg: CleaningInputConfig,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read raw dataset (Excel/parquet/TXT) without modifying it; separate invalid timestamps."""
    raw_path = input_cfg.raw_file
    if not raw_path.exists():
        raise FileNotFoundError(f"Raw dataset file not found: {raw_path}")

    if raw_path.is_dir():
        from gridsmart.ingestion.excel_loader import ingest_raw_excel_dataset

        raw_df, _ = ingest_raw_excel_dataset(raw_path)
    elif raw_path.suffix.lower() == ".parquet":
        raw_df = pd.read_parquet(raw_path)
    else:
        raw_df = pd.read_csv(
            raw_path,
            sep=input_cfg.delimiter,
            quotechar=input_cfg.quotechar,
            decimal=input_cfg.decimal_separator,
            encoding=input_cfg.encoding,
            low_memory=False,
        )

    if "Data_Source" in raw_df.columns:
        raw_df = raw_df.drop(columns=["Data_Source"])

    if raw_df.shape[1] < 2:
        raise ProcessingError(f"Raw dataset {raw_path} must have timestamp + customer columns")

    ts_col = raw_df.columns[0]
    if pd.api.types.is_datetime64_any_dtype(raw_df[ts_col]):
        raw_ts_strings = raw_df[ts_col].astype(str)
        parsed_ts = pd.to_datetime(raw_df[ts_col], errors="coerce")
    else:
        raw_ts_strings = raw_df[ts_col].astype(str)
        parsed_ts = pd.to_datetime(
            raw_ts_strings, format=input_cfg.timestamp_format, errors="coerce"
        )
    invalid_ts_mask = parsed_ts.isna()

    rejected_rows: list[dict[str, Any]] = []
    if invalid_ts_mask.any():
        for bad_idx in raw_df.index[invalid_ts_mask]:
            rejected_rows.append(
                {
                    "timestamp": raw_ts_strings.loc[bad_idx],
                    "customer_id": "__ROW__",
                    "raw_value": str(raw_ts_strings.loc[bad_idx]),
                    "stage": "timestamp_standardization",
                    "rejection_reason": "invalid_or_missing_timestamp",
                }
            )
        raw_df = raw_df.loc[~invalid_ts_mask].copy()
        parsed_ts = parsed_ts.loc[~invalid_ts_mask]

    value_df = raw_df.drop(columns=[ts_col]).copy()
    value_df.columns = [str(c).strip() for c in value_df.columns]

    # Coerce any non-float columns cleanly without silently changing valid numbers
    for col in value_df.columns:
        if pd.api.types.is_numeric_dtype(value_df[col]):
            value_df[col] = value_df[col].astype(np.float64)
        else:
            cleaned_str = (
                value_df[col]
                .astype(str)
                .str.strip()
                .str.replace(input_cfg.decimal_separator, ".", regex=False)
            )
            value_df[col] = pd.to_numeric(cleaned_str, errors="coerce").astype(np.float64)

    value_df.index = pd.DatetimeIndex(parsed_ts, name="timestamp")
    rejected_df = pd.DataFrame(
        rejected_rows,
        columns=["timestamp", "customer_id", "raw_value", "stage", "rejection_reason"],
    )
    return value_df, rejected_df


def _snapshot(df: pd.DataFrame, sampling_minutes: int) -> QualitySnapshot:
    arr = df.to_numpy(dtype=np.float64, copy=False)
    idx = df.index
    dup_count = int(idx.duplicated(keep="first").sum())
    if len(idx) > 1:
        expected = pd.date_range(idx.min(), idx.max(), freq=pd.Timedelta(minutes=sampling_minutes))
        miss_ts = int(len(expected.difference(idx)))
    else:
        miss_ts = 0

    finite_mask = np.isfinite(arr)
    row_totals = df.where(finite_mask).sum(axis=1, skipna=True).to_numpy(dtype=np.float64)
    return QualitySnapshot(
        row_count=int(df.shape[0]),
        customer_count=int(df.shape[1]),
        missing_timestamp_count=miss_ts,
        duplicate_timestamp_count=dup_count,
        missing_value_count=int(np.isnan(arr).sum()),
        negative_value_count=int((finite_mask & (arr < 0.0)).sum()),
        infinite_value_count=int(np.isinf(arr).sum()),
        zero_value_count=int((arr == 0.0).sum()),
        total_load_mean_kw=round(float(np.mean(row_totals)), 4) if len(row_totals) else 0.0,
        total_load_max_kw=round(float(np.max(row_totals)), 4) if len(row_totals) else 0.0,
    )


def _last_sunday_of_month(year: int, month: int) -> date:
    last_day = calendar.monthrange(year, month)[1]
    d = date(year, month, last_day)
    offset = (d.weekday() + 1) % 7
    return date(year, month, last_day - offset)


def _causal_impute_value(
    arr: np.ndarray,
    orig_valid_mask: np.ndarray,
    row_i: int,
    col_j: int,
    *,
    max_ffill_steps: int,
    seasonal_lag_steps: int,
    fallback_daily_lag_steps: int,
) -> tuple[float | None, str]:
    """Find a strictly past valid value without ever reading rows > row_i.

    Short-horizon forward-fill only reads originally observed valid values so
    ``max_ffill_steps`` strictly bounds consecutive forward-filled intervals.
    """
    # 1. Recent causal forward-fill from originally observed valid values
    for lag in range(1, max_ffill_steps + 1):
        prev_i = row_i - lag
        if prev_i >= 0 and orig_valid_mask[prev_i, col_j]:
            candidate = float(arr[prev_i, col_j])
            if np.isfinite(candidate) and candidate >= 0.0:
                return candidate, f"causal_ffill_lag_{lag}"

    # 2. Same-time-of-day prior week (strictly past)
    if row_i - seasonal_lag_steps >= 0:
        candidate = float(arr[row_i - seasonal_lag_steps, col_j])
        if np.isfinite(candidate) and candidate >= 0.0:
            return candidate, f"causal_seasonal_lag_{seasonal_lag_steps}"

    # 3. Same-time-of-day yesterday (strictly past)
    if row_i - fallback_daily_lag_steps >= 0:
        candidate = float(arr[row_i - fallback_daily_lag_steps, col_j])
        if np.isfinite(candidate) and candidate >= 0.0:
            return candidate, f"causal_daily_lag_{fallback_daily_lag_steps}"

    return None, "no_causal_past_candidate"


def run_cleaning_pipeline(settings: CleaningSettings) -> CleaningArtifacts:
    """Execute the deterministic, strictly causal Module 04 cleaning pipeline."""
    selected_customers = load_selected_customer_ids(settings.input.customer_profile_file)
    raw_df, rejected_ts_df = load_raw_for_cleaning(settings.input)

    missing_cols = [c for c in selected_customers if c not in raw_df.columns]
    if missing_cols:
        raise ProcessingError(f"Selected customers missing in raw dataset: {missing_cols[:5]}")

    raw_rows_total = int(raw_df.shape[0] + len(rejected_ts_df))
    raw_customers_total = int(raw_df.shape[1])

    # Filter to selected customers first, preserving raw before-snapshot on selected window
    selected_df = raw_df[selected_customers].sort_index(kind="mergesort")

    # Resolve duplicate timestamps per configured policy
    rejected_records: list[dict[str, Any]] = rejected_ts_df.to_dict("records")
    operations_records: list[dict[str, Any]] = []

    dup_mask = selected_df.index.duplicated(keep="first")
    dup_count = int(dup_mask.sum())
    duplicate_rows_removed = 0
    if dup_count > 0:
        policy = settings.policies.duplicate_timestamp_policy
        if policy == "keep_first":
            duplicate_rows_removed = dup_count
            for ts in selected_df.index[dup_mask]:
                rejected_records.append(
                    {
                        "timestamp": ts.strftime(settings.input.timestamp_format),
                        "customer_id": "__ROW__",
                        "raw_value": "duplicate_timestamp_row",
                        "stage": "deduplication",
                        "rejection_reason": "duplicate_timestamp_keep_first",
                    }
                )
            selected_df = selected_df.loc[~dup_mask].copy()
        elif policy == "mean":
            duplicate_rows_removed = dup_count
            for ts in selected_df.index[dup_mask].unique():
                operations_records.append(
                    {
                        "timestamp": ts.strftime(settings.input.timestamp_format),
                        "customer_id": "__ROW__",
                        "original_value": float("nan"),
                        "cleaned_value": float("nan"),
                        "operation_type": "duplicate_timestamp_averaged",
                        "reason": "duplicate_timestamp_mean_policy",
                        "is_imputed": False,
                        "is_spike_flagged": False,
                    }
                )
            selected_df = selected_df.groupby(level=0).mean()
        else:
            dup_all = selected_df.index.duplicated(keep=False)
            duplicate_rows_removed = int(dup_all.sum())
            for ts in selected_df.index[dup_all]:
                rejected_records.append(
                    {
                        "timestamp": ts.strftime(settings.input.timestamp_format),
                        "customer_id": "__ROW__",
                        "raw_value": "duplicate_timestamp_row",
                        "stage": "deduplication",
                        "rejection_reason": "duplicate_timestamp_reject_all",
                    }
                )
            selected_df = selected_df.loc[~dup_all].copy()

    # Window alignment
    win_start = pd.Timestamp(settings.window.start_timestamp)
    win_end = pd.Timestamp(settings.window.end_timestamp)
    pre_mask = selected_df.index < win_start
    post_mask = selected_df.index > win_end
    pre_window_excluded = int(pre_mask.sum())
    post_window_excluded = int(post_mask.sum())

    window_df = selected_df.loc[
        (selected_df.index >= win_start) & (selected_df.index <= win_end)
    ].copy()
    if window_df.empty:
        raise ProcessingError(f"No rows remain in configured window [{win_start}, {win_end}]")

    before_snapshot = _snapshot(window_df, settings.input.sampling_minutes)
    accepted_existing_before_quarantine = int(window_df.shape[0])

    # Reindex missing timestamps if configured
    expected_index = pd.date_range(
        win_start,
        win_end,
        freq=pd.Timedelta(minutes=settings.input.sampling_minutes),
        name="timestamp",
    )
    missing_ts = expected_index.difference(window_df.index)
    reindexed_missing_added = 0
    if len(missing_ts) > 0:
        if settings.policies.missing_timestamp_policy == "reindex_and_impute_causal":
            reindexed_missing_added = int(len(missing_ts))
            window_df = window_df.reindex(expected_index)
        else:
            for ts in missing_ts:
                rejected_records.append(
                    {
                        "timestamp": ts.strftime(settings.input.timestamp_format),
                        "customer_id": "__MISSING_ROW__",
                        "raw_value": "missing_timestamp",
                        "stage": "timestamp_completeness",
                        "rejection_reason": "missing_timestamp_quarantine_only",
                    }
                )

    arr = window_df.to_numpy(dtype=np.float64, copy=True)
    n_rows, n_cols = arr.shape
    timestamps = window_df.index
    imputed_counts = np.zeros(n_rows, dtype=np.int32)
    dst_adjusted_row = np.zeros(n_rows, dtype=bool)

    corrected_cells = 0
    imputed_cells = 0
    dst_adjusted_cells = 0

    # Quarantine or mark invalid negative / non-finite cells
    quarantine_row_mask = np.zeros(n_rows, dtype=bool)
    nonfinite_mask = ~np.isfinite(arr)
    neg_mask = np.isfinite(arr) & (arr < 0.0)

    if settings.policies.nonfinite_value_policy == "quarantine_row":
        bad_rows = nonfinite_mask.any(axis=1)
        quarantine_row_mask |= bad_rows
        for r_i in np.flatnonzero(bad_rows):
            rejected_records.append(
                {
                    "timestamp": timestamps[r_i].strftime(settings.input.timestamp_format),
                    "customer_id": "__ROW__",
                    "raw_value": "nonfinite_cell_present",
                    "stage": "value_validation",
                    "rejection_reason": "nonfinite_value_quarantine_row",
                }
            )
    if settings.policies.negative_value_policy == "quarantine_row":
        bad_rows = neg_mask.any(axis=1)
        quarantine_row_mask |= bad_rows
        for r_i in np.flatnonzero(bad_rows):
            rejected_records.append(
                {
                    "timestamp": timestamps[r_i].strftime(settings.input.timestamp_format),
                    "customer_id": "__ROW__",
                    "raw_value": "negative_cell_present",
                    "stage": "value_validation",
                    "rejection_reason": "negative_value_quarantine_row",
                }
            )

    # Track original values before causal overwriting so operation log is exact
    orig_arr = arr.copy()
    imputation_reasons: dict[tuple[int, int], str] = {}

    # Mark negative / inf cells as NaN for causal imputation if policy is impute_causal
    if settings.policies.nonfinite_value_policy == "impute_causal":
        for r_i, c_j in zip(*np.where(np.isinf(arr)), strict=True):
            imputation_reasons[(int(r_i), int(c_j))] = "infinite_value_imputed_causal"
            arr[r_i, c_j] = np.nan
    if settings.policies.negative_value_policy == "impute_causal":
        for r_i, c_j in zip(*np.where(neg_mask), strict=True):
            imputation_reasons[(int(r_i), int(c_j))] = "negative_value_imputed_causal"
            arr[r_i, c_j] = np.nan

    for r_i, c_j in zip(*np.where(np.isnan(orig_arr)), strict=True):
        if (int(r_i), int(c_j)) not in imputation_reasons:
            imputation_reasons[(int(r_i), int(c_j))] = (
                "missing_timestamp_row_imputed"
                if timestamps[r_i] in missing_ts
                else "missing_value_imputed_causal"
            )

    # DST Step 1: March spring-forward zero drops (0 at 01:00..01:45 when prior slot > 0)
    ts_to_pos = {ts: i for i, ts in enumerate(timestamps)}
    for yr in settings.dst.march_dst_years:
        dst_d = _last_sunday_of_month(yr, 3)
        for minute in (0, 15, 30, 45):
            ts = pd.Timestamp(datetime(dst_d.year, dst_d.month, dst_d.day, 1, minute))
            if ts not in ts_to_pos:
                continue
            r_i = ts_to_pos[ts]
            # Strictly past check against same-day 00:45 (row before 01:00)
            ref_ts = pd.Timestamp(datetime(dst_d.year, dst_d.month, dst_d.day, 0, 45))
            ref_i = ts_to_pos.get(ref_ts, r_i - 1)
            if ref_i < 0:
                continue
            zero_cols = np.flatnonzero((arr[r_i] == 0.0) & (arr[ref_i] > 0.0))
            if len(zero_cols) == 0:
                continue
            if settings.dst.march_zero_policy == "impute_causal":
                dst_adjusted_row[r_i] = True
                for c_j in zero_cols:
                    imputation_reasons[(int(r_i), int(c_j))] = "dst_march_spring_forward_zero_drop"
                    arr[r_i, c_j] = np.nan
            else:
                dst_adjusted_row[r_i] = True
                for c_j in zero_cols:
                    operations_records.append(
                        {
                            "timestamp": ts.strftime(settings.input.timestamp_format),
                            "customer_id": selected_customers[int(c_j)],
                            "original_value": 0.0,
                            "cleaned_value": 0.0,
                            "operation_type": "dst_march_zero_flagged",
                            "reason": "dst_march_spring_forward_flag_only",
                            "is_imputed": False,
                            "is_spike_flagged": False,
                        }
                    )

    # Execute strictly causal imputation in chronological order
    orig_valid_mask = np.isfinite(arr) & (arr >= 0.0)
    is_reindexed_row = (
        np.isin(timestamps, missing_ts) if len(missing_ts) > 0 else np.zeros(n_rows, dtype=bool)
    )
    nan_rows, nan_cols = np.where(np.isnan(arr))
    provisional_ops: list[tuple[int, dict[str, Any], bool]] = []
    for r_i, c_j in sorted(zip(nan_rows.tolist(), nan_cols.tolist(), strict=True)):
        if quarantine_row_mask[r_i]:
            continue
        replacement, method = _causal_impute_value(
            arr,
            orig_valid_mask,
            r_i,
            c_j,
            max_ffill_steps=settings.policies.max_causal_ffill_steps,
            seasonal_lag_steps=settings.policies.seasonal_lag_steps,
            fallback_daily_lag_steps=settings.policies.fallback_daily_lag_steps,
        )
        if replacement is None:
            if settings.policies.quarantine_if_unimputable:
                quarantine_row_mask[r_i] = True
                rejected_records.append(
                    {
                        "timestamp": timestamps[r_i].strftime(settings.input.timestamp_format),
                        "customer_id": selected_customers[c_j],
                        "raw_value": str(orig_arr[r_i, c_j]),
                        "stage": "causal_imputation",
                        "rejection_reason": f"unimputable_{method}",
                    }
                )
            else:
                raise ProcessingError(
                    f"Unable to causally impute ({timestamps[r_i]}, {selected_customers[c_j]})"
                )
        else:
            arr[r_i, c_j] = replacement
            reason = imputation_reasons.get((r_i, c_j), "causal_imputation")
            provisional_ops.append(
                (
                    r_i,
                    {
                        "timestamp": timestamps[r_i].strftime(settings.input.timestamp_format),
                        "customer_id": selected_customers[c_j],
                        "original_value": float(orig_arr[r_i, c_j]),
                        "cleaned_value": float(replacement),
                        "operation_type": f"imputed_{method}",
                        "reason": reason,
                        "is_imputed": True,
                        "is_spike_flagged": False,
                    },
                    reason == "dst_march_spring_forward_zero_drop",
                )
            )

    for r_i, op_dict, is_march_dst in provisional_ops:
        if quarantine_row_mask[r_i]:
            continue
        imputed_counts[r_i] += 1
        imputed_cells += 1
        corrected_cells += 1
        if is_march_dst:
            dst_adjusted_cells += 1
        operations_records.append(op_dict)

    # DST Step 2: October fall-back aggregated hour (compare 01:00..01:45 vs past 00:00..00:45)
    for yr in settings.dst.october_dst_years:
        dst_d = _last_sunday_of_month(yr, 10)
        target_indices = [
            ts_to_pos[ts]
            for m in (0, 15, 30, 45)
            if (ts := pd.Timestamp(datetime(dst_d.year, dst_d.month, dst_d.day, 1, m))) in ts_to_pos
        ]
        past_indices = [
            ts_to_pos[ts]
            for m in (0, 15, 30, 45)
            if (ts := pd.Timestamp(datetime(dst_d.year, dst_d.month, dst_d.day, 0, m))) in ts_to_pos
        ]
        if not target_indices or not past_indices:
            continue
        target_mean = float(np.nanmean(arr[target_indices].sum(axis=1)))
        past_mean = float(np.nanmean(arr[past_indices].sum(axis=1)))
        if (
            past_mean > 0
            and (target_mean / past_mean) >= settings.dst.october_spike_ratio_threshold
        ):
            for r_i in target_indices:
                if quarantine_row_mask[r_i]:
                    continue
                dst_adjusted_row[r_i] = True
                if settings.dst.october_double_policy == "halve_aggregated":
                    pre_vals = arr[r_i].copy()
                    arr[r_i] = pre_vals * 0.5
                    # Log aggregate / affected non-zero customer scaling
                    nonzero_c = np.flatnonzero(pre_vals > 0.0)
                    corrected_cells += int(len(nonzero_c))
                    dst_adjusted_cells += int(len(nonzero_c))
                    operations_records.append(
                        {
                            "timestamp": timestamps[r_i].strftime(settings.input.timestamp_format),
                            "customer_id": "__ROW_NONZERO__",
                            "original_value": float(pre_vals.sum()),
                            "cleaned_value": float(arr[r_i].sum()),
                            "operation_type": "dst_october_halve_aggregated",
                            "reason": (
                                f"dst_october_ratio_{target_mean / past_mean:.2f}_vs_00h_baseline"
                            ),
                            "is_imputed": False,
                            "is_spike_flagged": False,
                        }
                    )

    # Drop quarantined rows from accepted matrix
    keep_mask = ~quarantine_row_mask
    quarantined_unimputable_rows = int(quarantine_row_mask.sum())

    kept_arr = arr[keep_mask]
    kept_timestamps = timestamps[keep_mask]
    kept_imputed_counts = imputed_counts[keep_mask]
    kept_dst_adjusted = dst_adjusted_row[keep_mask]

    # Fit suspicious spike thresholds STRICTLY on training data (<= train_end_timestamp)
    train_end = pd.Timestamp(settings.window.train_end_timestamp)
    train_mask = kept_timestamps <= train_end
    if not train_mask.any():
        raise ProcessingError(
            f"No accepted training rows at or before train_end_timestamp={train_end}"
        )

    train_arr = kept_arr[train_mask]
    train_med = np.median(train_arr, axis=0)
    train_mad = np.median(np.abs(train_arr - train_med), axis=0)
    train_p99 = np.percentile(train_arr, 99, axis=0)

    thresholds = np.maximum(
        train_med + settings.spike_detection.mad_multiplier * (1.4826 * train_mad),
        train_p99 * settings.spike_detection.p99_multiplier,
    )
    # Guard against near-zero MAD/P99 collapsing threshold to 0
    thresholds = np.maximum(thresholds, 1e-6)
    spike_thresholds_map = {
        selected_customers[j]: round(float(thresholds[j]), 6) for j in range(n_cols)
    }

    # Flag suspicious spikes WITHOUT altering or removing values
    spike_mask = kept_arr > thresholds[None, :]
    kept_spike_counts = spike_mask.sum(axis=1).astype(np.int32)
    flagged_spike_cells = int(spike_mask.sum())

    spike_rows, spike_cols = np.where(spike_mask)
    for r_i, c_j in zip(spike_rows.tolist(), spike_cols.tolist(), strict=True):
        operations_records.append(
            {
                "timestamp": kept_timestamps[r_i].strftime(settings.input.timestamp_format),
                "customer_id": selected_customers[c_j],
                "original_value": float(kept_arr[r_i, c_j]),
                "cleaned_value": float(kept_arr[r_i, c_j]),
                "operation_type": "suspicious_spike_flagged",
                "reason": f"exceeded_train_threshold_{thresholds[c_j]:.4f}",
                "is_imputed": False,
                "is_spike_flagged": True,
            }
        )

    cleaned_values_df = pd.DataFrame(kept_arr, index=kept_timestamps, columns=selected_customers)
    after_snapshot = _snapshot(cleaned_values_df, settings.input.sampling_minutes)

    cleaned_df = cleaned_values_df.copy()
    cleaned_df["audit_imputed_count"] = kept_imputed_counts
    cleaned_df["audit_dst_adjusted"] = kept_dst_adjusted
    cleaned_df["audit_suspicious_spike_count"] = kept_spike_counts

    rejected_df = pd.DataFrame(
        rejected_records,
        columns=["timestamp", "customer_id", "raw_value", "stage", "rejection_reason"],
    )
    operations_df = pd.DataFrame(
        operations_records,
        columns=[
            "timestamp",
            "customer_id",
            "original_value",
            "cleaned_value",
            "operation_type",
            "reason",
            "is_imputed",
            "is_spike_flagged",
        ],
    )

    accepted_existing_rows = accepted_existing_before_quarantine - int(
        (quarantine_row_mask & ~is_reindexed_row).sum()
    )
    accepted_reindexed_rows = reindexed_missing_added - int(
        (quarantine_row_mask & is_reindexed_row).sum()
    )
    final_accepted_rows = int(cleaned_df.shape[0])
    total_target_cells = final_accepted_rows * n_cols
    unchanged_valid = max(0, total_target_cells - corrected_cells)

    reconciliation = ReconciliationSummary(
        raw_rows_total=raw_rows_total,
        raw_customers_total=raw_customers_total,
        selected_customers_count=n_cols,
        excluded_customers_count=raw_customers_total - n_cols,
        pre_window_excluded_rows=pre_window_excluded,
        post_window_excluded_rows=post_window_excluded,
        invalid_timestamp_rows_quarantined=int(len(rejected_ts_df)),
        duplicate_rows_removed=duplicate_rows_removed,
        quarantined_unimputable_rows=quarantined_unimputable_rows,
        accepted_existing_rows=accepted_existing_rows,
        reindexed_missing_rows_added=accepted_reindexed_rows,
        final_accepted_rows=final_accepted_rows,
        total_target_cells=total_target_cells,
        corrected_cells_count=corrected_cells,
        imputed_cells_count=imputed_cells,
        dst_adjusted_cells_count=dst_adjusted_cells,
        flagged_spike_cells_count=flagged_spike_cells,
        unchanged_valid_cells_count=unchanged_valid,
    )

    return CleaningArtifacts(
        cleaned_df=cleaned_df,
        customer_columns=selected_customers,
        rejected_df=rejected_df,
        operations_df=operations_df,
        before_snapshot=before_snapshot,
        after_snapshot=after_snapshot,
        reconciliation=reconciliation,
        spike_thresholds=spike_thresholds_map,
    )
