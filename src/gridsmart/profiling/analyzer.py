"""Core data profiling, quality diagnostics, and customer selection analysis."""

from __future__ import annotations

import calendar
import warnings
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel

from gridsmart.logging import get_logger
from gridsmart.profiling.config import CustomerSelectionRulesConfig, ProfilingInputConfig

logger = get_logger(__name__)


class DatasetOverview(BaseModel):
    """High-level structural and data-quality overview of the raw dataset."""

    file_path: str
    row_count: int
    column_count: int
    customer_count: int
    customer_id_sample_first: list[str]
    customer_id_sample_last: list[str]
    timestamp_dtype: str
    value_dtypes: list[str]
    memory_usage_mb: float
    first_timestamp: str
    last_timestamp: str
    expected_sampling_minutes: int
    observed_step_minutes_counts: dict[str, int]
    missing_timestamp_count: int
    missing_timestamps_sample: list[str]
    duplicate_timestamp_count: int
    duplicate_timestamps_sample: list[str]
    total_cells: int
    missing_value_count: int
    missing_value_pct: float
    zero_reading_count: int
    zero_reading_pct: float
    negative_reading_count: int
    infinite_value_count: int


class GlobalStatistics(BaseModel):
    """Descriptive statistics across all valid readings and total aggregate load."""

    cell_min_kw: float
    cell_p01_kw: float
    cell_p05_kw: float
    cell_p25_kw: float
    cell_median_kw: float
    cell_p75_kw: float
    cell_p95_kw: float
    cell_p99_kw: float
    cell_max_kw: float
    cell_mean_kw: float
    cell_std_kw: float
    aggregate_min_kw: float
    aggregate_p05_kw: float
    aggregate_p25_kw: float
    aggregate_median_kw: float
    aggregate_p75_kw: float
    aggregate_p95_kw: float
    aggregate_max_kw: float
    aggregate_mean_kw: float
    aggregate_std_kw: float


class DstDayAnalysis(BaseModel):
    """Empirical inspection of a European/Portuguese DST transition date."""

    date: str
    transition_type: str
    target_hour_mean_total_kw: float
    surrounding_hours_mean_total_kw: float
    ratio_to_surrounding: float | None
    zero_customer_count_at_0115: int
    total_customers: int


class PatternChangeSummary(BaseModel):
    """Year-over-year demand pattern shifts and customer onboarding counts."""

    onboarding_by_year: dict[str, int]
    yearly_aggregate_mean_kw: dict[str, float]
    yearly_aggregate_max_kw: dict[str, float]
    customers_with_gt_2x_yoy_shift: list[str]


class TemporalPatterns(BaseModel):
    """Aggregated hourly, day-of-week, monthly, and seasonal demand statistics (total kW)."""

    hourly_mean_kw: dict[str, float]
    hourly_median_kw: dict[str, float]
    hourly_p05_kw: dict[str, float]
    hourly_p95_kw: dict[str, float]
    day_of_week_mean_kw: dict[str, float]
    day_of_week_max_kw: dict[str, float]
    monthly_mean_kw: dict[str, float]
    monthly_max_kw: dict[str, float]
    weekly_mean_kw_min: float
    weekly_mean_kw_max: float
    seasonal_hourly_mean_kw: dict[str, dict[str, float]]


@dataclass
class ProfilingBundle:
    """Complete in-memory output of profiling analysis used for reports and plots."""

    overview: DatasetOverview
    global_stats: GlobalStatistics
    customer_profile: pd.DataFrame
    temporal_patterns: TemporalPatterns
    dst_analyses: list[DstDayAnalysis]
    pattern_changes: PatternChangeSummary
    rule_pass_counts: dict[str, int]
    daily_total_stats: pd.DataFrame
    monthly_zero_fraction: pd.DataFrame
    hourly_total_series: pd.Series
    october_dst_comparison: pd.DataFrame


def load_raw_dataframe(input_cfg: ProfilingInputConfig) -> pd.DataFrame:
    """Load raw dataset (Excel directory, ingested parquet, or delimited TXT) strictly read-only."""
    raw_path = input_cfg.raw_file
    if not raw_path.exists():
        raise FileNotFoundError(f"Raw dataset file not found: {raw_path}")

    logger.info("Loading raw dataset for profiling", extra={"raw_file": str(raw_path)})
    if raw_path.is_dir():
        from gridsmart.ingestion.excel_loader import ingest_raw_excel_dataset

        df, _ = ingest_raw_excel_dataset(raw_path)
    elif raw_path.suffix.lower() == ".parquet":
        df = pd.read_parquet(raw_path)
    else:
        df = pd.read_csv(
            raw_path,
            sep=input_cfg.delimiter,
            quotechar=input_cfg.quotechar,
            decimal=input_cfg.decimal_separator,
            encoding=input_cfg.encoding,
            index_col=0,
            low_memory=False,
        )
        df.index = pd.to_datetime(df.index, format=input_cfg.timestamp_format, errors="raise")
        df.index.name = "timestamp"
        df.columns = [str(col).strip() for col in df.columns]
        return df

    if "Data_Source" in df.columns:
        df = df.drop(columns=["Data_Source"])
    ts_col = "Timestamp" if "Timestamp" in df.columns else df.columns[0]
    df = df.dropna(subset=[ts_col]).copy()
    df.index = pd.to_datetime(df[ts_col])
    df.index.name = "timestamp"
    df = df.drop(columns=[ts_col])
    df.columns = [str(col).strip() for col in df.columns]
    return df


def _longest_true_run_per_column(mask: np.ndarray) -> np.ndarray:
    """Compute maximum consecutive True run length for each column in a 2D boolean array."""
    n_rows, n_cols = mask.shape
    if n_rows == 0:
        return np.zeros(n_cols, dtype=np.int64)

    max_runs = np.zeros(n_cols, dtype=np.int64)
    current = np.zeros(n_cols, dtype=np.int64)
    for idx in range(n_rows):
        row = mask[idx]
        current = np.where(row, current + 1, 0)
        max_runs = np.maximum(max_runs, current)
    return max_runs


def compute_dataset_overview(df: pd.DataFrame, sampling_minutes: int) -> DatasetOverview:
    """Analyze dimensions, dtypes, timestamps, missing/duplicate timestamps, and invalid values."""
    arr = df.to_numpy(dtype=np.float64, copy=False)
    n_rows, n_cols = df.shape
    total_cells = n_rows * n_cols

    nan_count = int(np.isnan(arr).sum())
    inf_count = int(np.isinf(arr).sum())
    zero_count = int((arr == 0.0).sum())
    neg_count = int((np.isfinite(arr) & (arr < 0.0)).sum())

    idx = df.index
    dup_mask = idx.duplicated(keep="first")
    dup_ts = [ts.strftime("%Y-%m-%d %H:%M:%S") for ts in idx[dup_mask][:10]]

    if len(idx) > 1:
        diffs_min = pd.Series(idx).diff().dropna().dt.total_seconds() / 60.0
        step_counts_raw = diffs_min.value_counts().to_dict()
        step_counts = {str(k): int(v) for k, v in sorted(step_counts_raw.items())}
        expected_idx = pd.date_range(
            idx.min(), idx.max(), freq=pd.Timedelta(minutes=sampling_minutes)
        )
        missing_idx = expected_idx.difference(idx)
        missing_ts_sample = [ts.strftime("%Y-%m-%d %H:%M:%S") for ts in missing_idx[:10]]
        missing_ts_count = int(len(missing_idx))
    else:
        step_counts = {}
        missing_ts_count = 0
        missing_ts_sample = []

    mem_mb = float(df.memory_usage(deep=True).sum() / (1024.0 * 1024.0))
    cols = list(df.columns)

    return DatasetOverview(
        file_path=str(df.attrs.get("source_path", "data/raw/LD2011_2014.txt")),
        row_count=n_rows,
        column_count=n_cols + 1,
        customer_count=n_cols,
        customer_id_sample_first=cols[:5],
        customer_id_sample_last=cols[-5:],
        timestamp_dtype=str(idx.dtype),
        value_dtypes=sorted({str(dt) for dt in df.dtypes.unique()}),
        memory_usage_mb=round(mem_mb, 2),
        first_timestamp=idx.min().strftime("%Y-%m-%d %H:%M:%S") if len(idx) else "",
        last_timestamp=idx.max().strftime("%Y-%m-%d %H:%M:%S") if len(idx) else "",
        expected_sampling_minutes=sampling_minutes,
        observed_step_minutes_counts=step_counts,
        missing_timestamp_count=missing_ts_count,
        missing_timestamps_sample=missing_ts_sample,
        duplicate_timestamp_count=int(dup_mask.sum()),
        duplicate_timestamps_sample=dup_ts,
        total_cells=total_cells,
        missing_value_count=nan_count,
        missing_value_pct=round((nan_count / total_cells) * 100.0, 6) if total_cells else 0.0,
        zero_reading_count=zero_count,
        zero_reading_pct=round((zero_count / total_cells) * 100.0, 4) if total_cells else 0.0,
        negative_reading_count=neg_count,
        infinite_value_count=inf_count,
    )


def compute_global_statistics(df: pd.DataFrame) -> GlobalStatistics:
    """Compute descriptive statistics across all raw readings and total demand."""
    arr = df.to_numpy(dtype=np.float64, copy=False)
    finite_vals = arr[np.isfinite(arr)]
    if finite_vals.size == 0:
        return GlobalStatistics(
            cell_min_kw=0.0,
            cell_p01_kw=0.0,
            cell_p05_kw=0.0,
            cell_p25_kw=0.0,
            cell_median_kw=0.0,
            cell_p75_kw=0.0,
            cell_p95_kw=0.0,
            cell_p99_kw=0.0,
            cell_max_kw=0.0,
            cell_mean_kw=0.0,
            cell_std_kw=0.0,
            aggregate_min_kw=0.0,
            aggregate_p05_kw=0.0,
            aggregate_p25_kw=0.0,
            aggregate_median_kw=0.0,
            aggregate_p75_kw=0.0,
            aggregate_p95_kw=0.0,
            aggregate_max_kw=0.0,
            aggregate_mean_kw=0.0,
            aggregate_std_kw=0.0,
        )

    pcts = np.percentile(finite_vals, [1, 5, 25, 50, 75, 95, 99])

    agg = df.where(np.isfinite(df)).sum(axis=1, skipna=True).to_numpy(dtype=np.float64)
    agg = agg[np.isfinite(agg)]
    agg_pcts = np.percentile(agg, [5, 25, 50, 75, 95])

    return GlobalStatistics(
        cell_min_kw=float(np.min(finite_vals)),
        cell_p01_kw=float(pcts[0]),
        cell_p05_kw=float(pcts[1]),
        cell_p25_kw=float(pcts[2]),
        cell_median_kw=float(pcts[3]),
        cell_p75_kw=float(pcts[4]),
        cell_p95_kw=float(pcts[5]),
        cell_p99_kw=float(pcts[6]),
        cell_max_kw=float(np.max(finite_vals)),
        cell_mean_kw=float(np.mean(finite_vals)),
        cell_std_kw=float(np.std(finite_vals, ddof=1)) if len(finite_vals) > 1 else 0.0,
        aggregate_min_kw=float(np.min(agg)),
        aggregate_p05_kw=float(agg_pcts[0]),
        aggregate_p25_kw=float(agg_pcts[1]),
        aggregate_median_kw=float(agg_pcts[2]),
        aggregate_p75_kw=float(agg_pcts[3]),
        aggregate_p95_kw=float(agg_pcts[4]),
        aggregate_max_kw=float(np.max(agg)),
        aggregate_mean_kw=float(np.mean(agg)),
        aggregate_std_kw=float(np.std(agg, ddof=1)) if len(agg) > 1 else 0.0,
    )


def compute_customer_profiles(
    df: pd.DataFrame,
    rules: CustomerSelectionRulesConfig,
    *,
    extreme_iqr_multiplier: float = 3.0,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Compute per-customer completeness, activity windows, statistics, and selection flags."""
    n_rows, n_cols = df.shape
    idx = df.index
    arr = df.to_numpy(dtype=np.float64, copy=False)

    missing_counts = np.isnan(arr).sum(axis=0)
    inf_counts = np.isinf(arr).sum(axis=0)
    neg_counts = (np.isfinite(arr) & (arr < 0.0)).sum(axis=0)
    zero_counts = (arr == 0.0).sum(axis=0)

    nonzero_mask = arr > 0.0
    has_nonzero = nonzero_mask.any(axis=0)
    first_nz_idx = np.where(has_nonzero, nonzero_mask.argmax(axis=0), n_rows)
    last_nz_idx = np.where(has_nonzero, n_rows - 1 - nonzero_mask[::-1].argmax(axis=0), -1)

    # Quantiles and extreme IQR counts per column using vectorized finite arrays
    safe_arr = np.where(np.isfinite(arr), arr, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        pct_matrix = np.nanpercentile(safe_arr, [1, 5, 25, 50, 75, 95, 99], axis=0)
        mins = np.nanmin(safe_arr, axis=0)
        maxs = np.nanmax(safe_arr, axis=0)
        means = np.nanmean(safe_arr, axis=0)
        stds = np.nanstd(safe_arr, axis=0, ddof=1 if n_rows > 1 else 0)

    pct_matrix = np.nan_to_num(pct_matrix, nan=0.0)
    mins = np.nan_to_num(mins, nan=0.0)
    maxs = np.nan_to_num(maxs, nan=0.0)
    means = np.nan_to_num(means, nan=0.0)
    stds = np.nan_to_num(stds, nan=0.0)

    iqr = pct_matrix[4] - pct_matrix[2]
    upper_fence = pct_matrix[4] + extreme_iqr_multiplier * iqr
    extreme_counts = np.nansum(safe_arr > upper_fence, axis=0)

    # Active-span zero statistics
    active_span_intervals = np.zeros(n_cols, dtype=np.int64)
    active_zero_counts = np.zeros(n_cols, dtype=np.int64)
    max_consec_active_zeros = np.zeros(n_cols, dtype=np.int64)

    # Build a masked boolean array for active-span zeros to compute longest consecutive run
    row_positions = np.arange(n_rows)[:, None]
    in_active_span = (
        has_nonzero[None, :]
        & (row_positions >= first_nz_idx[None, :])
        & (row_positions <= last_nz_idx[None, :])
    )
    active_zero_mask = in_active_span & (arr == 0.0)
    active_span_intervals = in_active_span.sum(axis=0)
    active_zero_counts = active_zero_mask.sum(axis=0)
    max_consec_active_zeros = _longest_true_run_per_column(active_zero_mask)

    # Yearly mean kW per customer
    years_present = sorted(idx.year.unique().tolist())
    yearly_means: dict[int, np.ndarray] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        for yr in years_present:
            yr_mask = idx.year == yr
            yr_arr = safe_arr[yr_mask]
            yearly_means[yr] = np.nan_to_num(np.nanmean(yr_arr, axis=0), nan=0.0)

    max_first_ts = pd.Timestamp(rules.max_first_nonzero_timestamp)
    min_last_ts = pd.Timestamp(rules.min_last_nonzero_timestamp)

    records: list[dict[str, Any]] = []
    rule_pass_counts: dict[str, int] = {
        "total_customers": n_cols,
        "pass_missing_fraction": 0,
        "pass_negative_count": 0,
        "pass_infinite_count": 0,
        "pass_active_start": 0,
        "pass_active_end": 0,
        "pass_active_zero_fraction": 0,
        "pass_max_consecutive_zeros": 0,
        "pass_min_mean_and_std": 0,
        "selected_all_rules": 0,
    }

    for col_i, cid in enumerate(df.columns):
        miss = int(missing_counts[col_i])
        inf_c = int(inf_counts[col_i])
        neg_c = int(neg_counts[col_i])
        zero_c = int(zero_counts[col_i])

        completeness_pct = ((n_rows - miss) / n_rows) * 100.0 if n_rows else 0.0
        missing_frac = miss / n_rows if n_rows else 1.0
        zero_pct = (zero_c / n_rows) * 100.0 if n_rows else 0.0

        active_span = int(active_span_intervals[col_i])
        active_zeros = int(active_zero_counts[col_i])
        active_zero_frac = (active_zeros / active_span) if active_span > 0 else 1.0
        max_consec = int(max_consec_active_zeros[col_i])

        if has_nonzero[col_i]:
            f_ts = idx[int(first_nz_idx[col_i])]
            l_ts = idx[int(last_nz_idx[col_i])]
            leading_zeros = int(first_nz_idx[col_i])
            trailing_zeros = int(n_rows - 1 - last_nz_idx[col_i])
        else:
            f_ts = None
            l_ts = None
            leading_zeros = n_rows
            trailing_zeros = 0

        mean_val = float(means[col_i])
        std_val = float(stds[col_i])

        # YoY mean ratio across consecutive full active years
        active_yr_means = [
            float(yearly_means[yr][col_i])
            for yr in years_present
            if f_ts is not None and yr > f_ts.year and np.isfinite(yearly_means[yr][col_i])
        ]
        if len(active_yr_means) >= 2 and min(active_yr_means) > 0:
            yoy_ratio = max(
                max(a / b, b / a)
                for a, b in zip(active_yr_means[:-1], active_yr_means[1:], strict=True)
                if a > 0 and b > 0
            )
        else:
            yoy_ratio = 1.0

        reasons: list[str] = []
        if missing_frac <= rules.max_missing_fraction:
            rule_pass_counts["pass_missing_fraction"] += 1
        else:
            reasons.append("missing_fraction_exceeded")

        if neg_c <= rules.max_negative_count:
            rule_pass_counts["pass_negative_count"] += 1
        else:
            reasons.append("negative_values_present")

        if inf_c <= rules.max_infinite_count:
            rule_pass_counts["pass_infinite_count"] += 1
        else:
            reasons.append("infinite_values_present")

        if f_ts is not None and f_ts <= max_first_ts:
            rule_pass_counts["pass_active_start"] += 1
        else:
            reasons.append("first_nonzero_after_cutoff")

        if l_ts is not None and l_ts >= min_last_ts:
            rule_pass_counts["pass_active_end"] += 1
        else:
            reasons.append("inactive_before_end_cutoff")

        if active_zero_frac <= rules.max_active_zero_fraction:
            rule_pass_counts["pass_active_zero_fraction"] += 1
        else:
            reasons.append("active_zero_fraction_exceeded")

        if max_consec <= rules.max_consecutive_active_zero_intervals:
            rule_pass_counts["pass_max_consecutive_zeros"] += 1
        else:
            reasons.append("consecutive_zero_streak_exceeded")

        if mean_val >= rules.min_mean_kw and std_val >= rules.min_std_kw:
            rule_pass_counts["pass_min_mean_and_std"] += 1
        else:
            reasons.append("insufficient_mean_or_variance")

        selected = len(reasons) == 0
        if selected:
            rule_pass_counts["selected_all_rules"] += 1

        row_dict: dict[str, Any] = {
            "customer_id": cid,
            "row_count": n_rows,
            "missing_count": miss,
            "completeness_pct": round(completeness_pct, 4),
            "zero_count": zero_c,
            "zero_pct": round(zero_pct, 4),
            "negative_count": neg_c,
            "infinite_count": inf_c,
            "first_nonzero_timestamp": f_ts.strftime("%Y-%m-%d %H:%M:%S") if f_ts else "",
            "last_nonzero_timestamp": l_ts.strftime("%Y-%m-%d %H:%M:%S") if l_ts else "",
            "leading_zero_intervals": leading_zeros,
            "trailing_zero_intervals": trailing_zeros,
            "active_span_intervals": active_span,
            "active_zero_count": active_zeros,
            "active_zero_pct": round(active_zero_frac * 100.0, 4),
            "max_consecutive_active_zeros": max_consec,
            "min_kw": round(float(mins[col_i]), 6),
            "p01_kw": round(float(pct_matrix[0, col_i]), 6),
            "p05_kw": round(float(pct_matrix[1, col_i]), 6),
            "p25_kw": round(float(pct_matrix[2, col_i]), 6),
            "median_kw": round(float(pct_matrix[3, col_i]), 6),
            "p75_kw": round(float(pct_matrix[4, col_i]), 6),
            "p95_kw": round(float(pct_matrix[5, col_i]), 6),
            "p99_kw": round(float(pct_matrix[6, col_i]), 6),
            "max_kw": round(float(maxs[col_i]), 6),
            "mean_kw": round(mean_val, 6),
            "std_kw": round(std_val, 6),
            "extreme_high_iqr_count": int(extreme_counts[col_i]),
            "yoy_pattern_shift_ratio": round(float(yoy_ratio), 4),
            "selected_for_community": selected,
            "rejection_reasons": "|".join(reasons),
        }
        for yr in years_present:
            row_dict[f"yearly_mean_{yr}"] = round(float(yearly_means[yr][col_i]), 6)
        records.append(row_dict)

    return pd.DataFrame.from_records(records), rule_pass_counts


def _last_sunday_of_month(year: int, month: int) -> date:
    last_day = calendar.monthrange(year, month)[1]
    d = date(year, month, last_day)
    offset = (d.weekday() + 1) % 7  # Sunday is 6; (6+1)%7 == 0
    return date(year, month, last_day - offset)


def analyze_dst_anomalies(df: pd.DataFrame) -> tuple[list[DstDayAnalysis], pd.DataFrame]:
    """Quantify March spring-forward and October fall-back DST anomalies in raw data."""
    if df.empty:
        return [], pd.DataFrame()

    row_total = df.sum(axis=1, skipna=True)
    zero_count_per_row = (df == 0.0).sum(axis=1)
    n_customers = df.shape[1]
    years = sorted(df.index.year.unique().tolist())

    analyses: list[DstDayAnalysis] = []
    oct_comparison_rows: list[dict[str, Any]] = []

    for yr in years:
        for month, t_type in ((3, "spring_forward"), (10, "fall_back")):
            dst_date = _last_sunday_of_month(yr, month)
            target_start = pd.Timestamp(datetime(dst_date.year, dst_date.month, dst_date.day, 1, 0))
            target_end = pd.Timestamp(datetime(dst_date.year, dst_date.month, dst_date.day, 1, 45))
            target_slice = row_total.loc[
                (row_total.index >= target_start) & (row_total.index <= target_end)
            ]
            if target_slice.empty:
                continue

            pre_start = pd.Timestamp(datetime(dst_date.year, dst_date.month, dst_date.day, 0, 0))
            pre_end = pd.Timestamp(datetime(dst_date.year, dst_date.month, dst_date.day, 0, 45))
            post_start = pd.Timestamp(datetime(dst_date.year, dst_date.month, dst_date.day, 2, 0))
            post_end = pd.Timestamp(datetime(dst_date.year, dst_date.month, dst_date.day, 2, 45))

            pre_slice = row_total.loc[(row_total.index >= pre_start) & (row_total.index <= pre_end)]
            post_slice = row_total.loc[
                (row_total.index >= post_start) & (row_total.index <= post_end)
            ]
            surrounding = pd.concat([pre_slice, post_slice])
            target_mean = float(target_slice.mean())
            surr_mean = float(surrounding.mean()) if not surrounding.empty else 0.0
            ratio = round(target_mean / surr_mean, 4) if surr_mean > 0 else None

            ts_0115 = pd.Timestamp(datetime(dst_date.year, dst_date.month, dst_date.day, 1, 15))
            if ts_0115 in zero_count_per_row.index:
                z_val = zero_count_per_row.loc[ts_0115]
                z_count = int(z_val.iloc[0]) if isinstance(z_val, pd.Series) else int(z_val)
            else:
                z_count = 0

            analyses.append(
                DstDayAnalysis(
                    date=dst_date.isoformat(),
                    transition_type=t_type,
                    target_hour_mean_total_kw=round(target_mean, 2),
                    surrounding_hours_mean_total_kw=round(surr_mean, 2),
                    ratio_to_surrounding=ratio,
                    zero_customer_count_at_0115=z_count,
                    total_customers=n_customers,
                )
            )

            if t_type == "fall_back":
                for val in pre_slice:
                    oct_comparison_rows.append(
                        {"year": yr, "window": "00:00-00:45", "total_kw": float(val)}
                    )
                for val in target_slice:
                    oct_comparison_rows.append(
                        {"year": yr, "window": "01:00-01:45 (DST)", "total_kw": float(val)}
                    )
                for val in post_slice:
                    oct_comparison_rows.append(
                        {"year": yr, "window": "02:00-02:45", "total_kw": float(val)}
                    )

    return analyses, pd.DataFrame.from_records(oct_comparison_rows)


def compute_temporal_patterns(
    df: pd.DataFrame,
) -> tuple[TemporalPatterns, pd.DataFrame, pd.Series]:
    """Compute hourly, day-of-week, weekly, monthly, and seasonal demand summaries."""
    total_series = df.sum(axis=1, skipna=True)
    hourly_series = total_series.resample("1h").mean()

    daily_stats = total_series.resample("1D").agg(["mean", "max", "min"])
    weekly_mean = total_series.resample("1W").mean()
    monthly_stats = total_series.resample("1ME").agg(["mean", "max"])

    hourly_grp = total_series.groupby(total_series.index.hour)
    dow_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    dow_grp = total_series.groupby(total_series.index.dayofweek)

    season_map = {
        12: "Winter",
        1: "Winter",
        2: "Winter",
        3: "Spring",
        4: "Spring",
        5: "Spring",
        6: "Summer",
        7: "Summer",
        8: "Summer",
        9: "Autumn",
        10: "Autumn",
        11: "Autumn",
    }
    seasons = total_series.index.month.map(season_map)
    seasonal_hourly: dict[str, dict[str, float]] = {}
    for season_name in ("Winter", "Spring", "Summer", "Autumn"):
        sub = total_series[seasons == season_name]
        if sub.empty:
            continue
        hr_means = sub.groupby(sub.index.hour).mean()
        seasonal_hourly[season_name] = {
            f"{int(hr):02d}": round(float(val), 2) for hr, val in hr_means.items()
        }

    patterns = TemporalPatterns(
        hourly_mean_kw={f"{int(h):02d}": round(float(v), 2) for h, v in hourly_grp.mean().items()},
        hourly_median_kw={
            f"{int(h):02d}": round(float(v), 2) for h, v in hourly_grp.median().items()
        },
        hourly_p05_kw={
            f"{int(h):02d}": round(float(v), 2) for h, v in hourly_grp.quantile(0.05).items()
        },
        hourly_p95_kw={
            f"{int(h):02d}": round(float(v), 2) for h, v in hourly_grp.quantile(0.95).items()
        },
        day_of_week_mean_kw={
            dow_names[int(d)]: round(float(v), 2) for d, v in dow_grp.mean().items()
        },
        day_of_week_max_kw={
            dow_names[int(d)]: round(float(v), 2) for d, v in dow_grp.max().items()
        },
        monthly_mean_kw={
            idx.strftime("%Y-%m"): round(float(v), 2) for idx, v in monthly_stats["mean"].items()
        },
        monthly_max_kw={
            idx.strftime("%Y-%m"): round(float(v), 2) for idx, v in monthly_stats["max"].items()
        },
        weekly_mean_kw_min=round(float(weekly_mean.min()), 2) if not weekly_mean.empty else 0.0,
        weekly_mean_kw_max=round(float(weekly_mean.max()), 2) if not weekly_mean.empty else 0.0,
        seasonal_hourly_mean_kw=seasonal_hourly,
    )
    return patterns, daily_stats, hourly_series


def analyze_pattern_changes(
    df: pd.DataFrame,
    customer_profile: pd.DataFrame,
) -> PatternChangeSummary:
    """Summarize customer onboarding by year and multi-year demand pattern shifts."""
    first_ts = pd.to_datetime(customer_profile["first_nonzero_timestamp"], errors="coerce").dropna()
    onboarding_counts = {
        str(int(yr)): int(cnt) for yr, cnt in first_ts.dt.year.value_counts().sort_index().items()
    }

    total_series = df.sum(axis=1, skipna=True)
    yr_grp = total_series.groupby(total_series.index.year)
    yearly_mean = {str(int(yr)): round(float(v), 2) for yr, v in yr_grp.mean().items()}
    yearly_max = {str(int(yr)): round(float(v), 2) for yr, v in yr_grp.max().items()}

    shifted = customer_profile.loc[
        customer_profile["yoy_pattern_shift_ratio"] >= 2.0, "customer_id"
    ].tolist()

    return PatternChangeSummary(
        onboarding_by_year=onboarding_counts,
        yearly_aggregate_mean_kw=yearly_mean,
        yearly_aggregate_max_kw=yearly_max,
        customers_with_gt_2x_yoy_shift=[str(c) for c in shifted],
    )


def run_profiling_analysis(
    df: pd.DataFrame,
    rules: CustomerSelectionRulesConfig,
    *,
    extreme_iqr_multiplier: float = 3.0,
    sampling_minutes: int = 15,
) -> ProfilingBundle:
    """Execute full Module 03 profiling analysis on a read-only DataFrame."""
    overview = compute_dataset_overview(df, sampling_minutes=sampling_minutes)
    global_stats = compute_global_statistics(df)
    customer_profile, rule_pass_counts = compute_customer_profiles(
        df, rules, extreme_iqr_multiplier=extreme_iqr_multiplier
    )
    temporal_patterns, daily_stats, hourly_series = compute_temporal_patterns(df)
    dst_analyses, oct_comparison = analyze_dst_anomalies(df)
    pattern_changes = analyze_pattern_changes(df, customer_profile)

    # Monthly zero fraction per customer for heatmap visualization
    monthly_zero = (df == 0.0).resample("1ME").mean()

    return ProfilingBundle(
        overview=overview,
        global_stats=global_stats,
        customer_profile=customer_profile,
        temporal_patterns=temporal_patterns,
        dst_analyses=dst_analyses,
        pattern_changes=pattern_changes,
        rule_pass_counts=rule_pass_counts,
        daily_total_stats=daily_stats,
        monthly_zero_fraction=monthly_zero,
        hourly_total_series=hourly_series,
        october_dst_comparison=oct_comparison,
    )
