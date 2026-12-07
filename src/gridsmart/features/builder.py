"""Reusable causal time-series feature builder, validator, and chronological splitter."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from gridsmart.exceptions import DataValidationError, ProcessingError
from gridsmart.features.config import ChronologicalSplitConfig, FeatureSettings
from gridsmart.features.schema import (
    FeatureSchema,
    FeatureSpec,
    SplitBoundaryInfo,
    TrainingScalerStat,
    build_feature_specs,
)
from gridsmart.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class FeatureBuildStats:
    """Audit statistics from building features from an hourly dataset."""

    input_rows: int
    dropped_insufficient_history_rows: int
    dropped_timestamps_start: str | None
    dropped_timestamps_end: str | None
    retained_rows: int
    feature_count: int


def build_feature_dataframe(
    hourly_df: pd.DataFrame,
    settings: FeatureSettings,
    *,
    drop_insufficient_history: bool = True,
) -> tuple[pd.DataFrame, FeatureSchema, FeatureBuildStats]:
    """Generate strictly causal features with identical logic for training and inference."""
    ts_col = settings.dataset.timestamp_column
    target_col = settings.dataset.target_column

    if hourly_df.empty:
        raise ProcessingError("Hourly input DataFrame is empty; cannot build features")
    if ts_col not in hourly_df.columns:
        raise DataValidationError(f"Missing timestamp column: {ts_col}")
    if target_col not in hourly_df.columns:
        raise DataValidationError(f"Missing target column: {target_col}")

    work = hourly_df.copy()
    work[ts_col] = pd.to_datetime(work[ts_col], errors="raise")
    if work[ts_col].isna().any():
        raise DataValidationError("Hourly dataset contains NaT timestamps")
    if work[ts_col].duplicated().any():
        raise DataValidationError("Hourly dataset contains duplicate timestamps")

    work = work.sort_values(ts_col, kind="mergesort").reset_index(drop=True)
    observed_timestamps = pd.DatetimeIndex(work[ts_col])

    # Reindex onto an exact 1-hour grid so lags always map to exact (t - k hours)
    freq = pd.Timedelta(minutes=settings.dataset.resolution_minutes)
    full_grid = pd.date_range(observed_timestamps.min(), observed_timestamps.max(), freq=freq)
    grid_df = work.set_index(ts_col).reindex(full_grid)

    target_series = grid_df[target_col].astype(np.float64)
    shifted_target = target_series.shift(1)

    feat_data: dict[str, pd.Series | np.ndarray] = {
        ts_col: full_grid,
        target_col: target_series.to_numpy(dtype=np.float64),
    }

    hour_of_day = full_grid.hour.astype(np.int32)
    day_of_week = full_grid.dayofweek.astype(np.int32)
    month = full_grid.month.astype(np.int32)
    is_weekend = (day_of_week >= 5).astype(np.int32)

    feat_data["hour_of_day"] = hour_of_day
    feat_data["day_of_week"] = day_of_week
    feat_data["month"] = month
    feat_data["is_weekend"] = is_weekend

    if settings.features.include_cyclical:
        feat_data["hour_sin"] = np.sin(2.0 * np.pi * hour_of_day / 24.0)
        feat_data["hour_cos"] = np.cos(2.0 * np.pi * hour_of_day / 24.0)
        feat_data["dow_sin"] = np.sin(2.0 * np.pi * day_of_week / 7.0)
        feat_data["dow_cos"] = np.cos(2.0 * np.pi * day_of_week / 7.0)

    for lag in sorted(settings.features.lag_hours):
        feat_data[f"lag_{lag}h"] = target_series.shift(lag).to_numpy(dtype=np.float64)

    for win in sorted(settings.features.rolling_windows_hours):
        rolled = shifted_target.rolling(window=win, min_periods=win)
        feat_data[f"rolling_mean_{win}h"] = rolled.mean().to_numpy(dtype=np.float64)
        feat_data[f"rolling_std_{win}h"] = rolled.std(ddof=1).to_numpy(dtype=np.float64)
        feat_data[f"rolling_min_{win}h"] = rolled.min().to_numpy(dtype=np.float64)
        feat_data[f"rolling_max_{win}h"] = rolled.max().to_numpy(dtype=np.float64)

    if settings.features.include_quality_lags:
        for req_q in (
            "is_complete_hour",
            "completeness_ratio",
            "imputed_cell_count",
            "dst_adjusted_intervals",
        ):
            if req_q not in grid_df.columns:
                raise DataValidationError(f"Missing quality indicator column: {req_q}")

        is_comp = grid_df["is_complete_hour"].astype(np.float64)
        comp_ratio = grid_df["completeness_ratio"].astype(np.float64)
        imp_cells = grid_df["imputed_cell_count"].astype(np.float64)
        dst_ints = grid_df["dst_adjusted_intervals"].astype(np.float64)

        feat_data["lag_1h_is_complete_hour"] = is_comp.shift(1).to_numpy(dtype=np.float64)
        feat_data["lag_1h_completeness_ratio"] = comp_ratio.shift(1).to_numpy(dtype=np.float64)
        feat_data["lag_1h_imputed_cell_count"] = imp_cells.shift(1).to_numpy(dtype=np.float64)
        feat_data["lag_1h_dst_adjusted_intervals"] = dst_ints.shift(1).to_numpy(dtype=np.float64)
        feat_data["rolling_24h_imputed_cells"] = (
            imp_cells.shift(1).rolling(window=24, min_periods=24).sum().to_numpy(dtype=np.float64)
        )
        feat_data["rolling_24h_complete_hours"] = (
            is_comp.shift(1).rolling(window=24, min_periods=24).sum().to_numpy(dtype=np.float64)
        )

    specs = build_feature_specs(settings)
    feature_names = [s.name for s in specs]
    ordered_cols = [ts_col, target_col, *feature_names]

    full_feat_df = pd.DataFrame(feat_data)[ordered_cols]
    # Keep only rows that exist in the observed hourly dataset
    observed_mask = full_feat_df[ts_col].isin(observed_timestamps)
    feat_df = full_feat_df.loc[observed_mask].reset_index(drop=True)

    # Identify rows lacking complete historical context or containing invalid target/features
    numeric_cols = [target_col, *feature_names]
    valid_mask = np.isfinite(feat_df[numeric_cols].to_numpy(dtype=np.float64)).all(axis=1)
    dropped_count = int((~valid_mask).sum())

    dropped_start: str | None = None
    dropped_end: str | None = None
    if dropped_count > 0:
        bad_ts = feat_df.loc[~valid_mask, ts_col]
        dropped_start = bad_ts.min().strftime("%Y-%m-%d %H:%M:%S")
        dropped_end = bad_ts.max().strftime("%Y-%m-%d %H:%M:%S")

    if drop_insufficient_history:
        if dropped_count > 0 and settings.features.insufficient_history_policy == "raise":
            raise DataValidationError(
                f"{dropped_count} row(s) lack sufficient historical context "
                f"({dropped_start} to {dropped_end})"
            )
        feat_df = feat_df.loc[valid_mask].reset_index(drop=True)
        if feat_df.empty:
            raise ProcessingError(
                "No valid rows remain after dropping insufficient historical context"
            )
        for spec in specs:
            if spec.dtype == "int32":
                feat_df[spec.name] = feat_df[spec.name].astype(np.int32)
            else:
                feat_df[spec.name] = feat_df[spec.name].astype(np.float64)

    max_lookback = max((s.lookback_hours for s in specs), default=0)
    schema = FeatureSchema(
        dataset_id=settings.dataset.dataset_id,
        feature_version=settings.dataset.feature_version,
        timestamp_column=ts_col,
        target_column=target_col,
        target_unit=settings.dataset.target_unit,
        max_lookback_hours=max_lookback,
        feature_names=feature_names,
        features=specs,
    )
    stats = FeatureBuildStats(
        input_rows=int(len(work)),
        dropped_insufficient_history_rows=dropped_count if drop_insufficient_history else 0,
        dropped_timestamps_start=dropped_start if drop_insufficient_history else None,
        dropped_timestamps_end=dropped_end if drop_insufficient_history else None,
        retained_rows=int(len(feat_df)),
        feature_count=len(feature_names),
    )
    return feat_df, schema, stats


def build_inference_feature_row(
    history_df: pd.DataFrame,
    target_timestamp: pd.Timestamp | str,
    settings: FeatureSettings,
) -> pd.DataFrame:
    """Generate a single inference feature row for target_timestamp using only prior history."""
    ts = pd.Timestamp(target_timestamp)
    ts_col = settings.dataset.timestamp_column
    target_col = settings.dataset.target_column

    hist = history_df.copy()
    hist[ts_col] = pd.to_datetime(hist[ts_col])
    hist = hist.loc[hist[ts_col] < ts].copy()

    placeholder: dict[str, object] = {ts_col: ts, target_col: 0.0}
    if settings.features.include_quality_lags:
        placeholder["is_complete_hour"] = True
        placeholder["completeness_ratio"] = 1.0
        placeholder["imputed_cell_count"] = 0
        placeholder["dst_adjusted_intervals"] = 0

    combined = pd.concat([hist, pd.DataFrame([placeholder])], ignore_index=True)
    feat_df, schema, _ = build_feature_dataframe(
        combined, settings, drop_insufficient_history=False
    )
    row_df = feat_df.loc[feat_df[ts_col] == ts].copy()
    if row_df.empty:
        raise ProcessingError(f"Failed to construct inference row for {ts}")

    # Validate ONLY feature columns (target_col at inference time is unknown placeholder)
    validate_feature_frame(row_df, schema, require_valid_target=False)
    for spec in schema.features:
        row_df[spec.name] = row_df[spec.name].astype(
            np.int32 if spec.dtype == "int32" else np.float64
        )
    return row_df[[ts_col, *schema.feature_names]].reset_index(drop=True)


def validate_feature_frame(
    df: pd.DataFrame,
    schema: FeatureSchema,
    *,
    require_valid_target: bool = True,
) -> None:
    """Validate that a feature DataFrame matches the schema without NaNs or infinities."""
    if df.empty:
        raise DataValidationError("Feature DataFrame is empty")

    required = [schema.timestamp_column, *schema.feature_names]
    if require_valid_target:
        required.append(schema.target_column)

    missing = [col for col in required if col not in df.columns]
    if missing:
        raise DataValidationError(f"Missing required feature columns: {missing[:5]}")

    ts_series = pd.to_datetime(df[schema.timestamp_column], errors="coerce")
    if ts_series.isna().any():
        raise DataValidationError("Feature DataFrame contains invalid timestamps")
    if not ts_series.is_monotonic_increasing:
        raise DataValidationError("Feature DataFrame timestamps are not monotonically increasing")
    if ts_series.duplicated().any():
        raise DataValidationError("Feature DataFrame contains duplicate timestamps")

    check_cols = (
        [schema.target_column, *schema.feature_names]
        if require_valid_target
        else list(schema.feature_names)
    )
    arr = df[check_cols].to_numpy(dtype=np.float64)
    if np.isnan(arr).any() or np.isinf(arr).any():
        raise DataValidationError("Feature DataFrame contains NaN or infinite values")


def split_chronological(
    feature_df: pd.DataFrame,
    split_cfg: ChronologicalSplitConfig,
    *,
    timestamp_col: str = "timestamp_start",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split a sorted feature DataFrame strictly chronologically (train / val / test).

    When ``align_to_evaluation_window`` is enabled and enough complete windows
    exist, split boundaries are aligned to complete ``evaluation_window_hours``
    (default 24h) blocks so complete 24-hour evaluation windows remain wholly
    inside their respective dataset partitions.
    """
    n = len(feature_df)
    if n < 3:
        raise ProcessingError(f"Need at least 3 rows for train/val/test split, got {n}")

    ordered = feature_df.sort_values(timestamp_col, kind="mergesort").reset_index(drop=True)
    win_h = split_cfg.evaluation_window_hours

    if split_cfg.align_to_evaluation_window and win_h > 1 and n >= 3 * win_h:
        total_blocks = n // win_h
        remainder = n % win_h
        val_blocks = max(1, round(total_blocks * split_cfg.validation_ratio))
        test_blocks = max(1, round(total_blocks * split_cfg.test_ratio))
        train_blocks = total_blocks - val_blocks - test_blocks
        if train_blocks < 1:
            train_blocks = 1
            if val_blocks > 1:
                val_blocks -= 1
            elif test_blocks > 1:
                test_blocks -= 1

        n_train = remainder + train_blocks * win_h
        n_val = val_blocks * win_h
        n_test = test_blocks * win_h
    else:
        n_train = max(1, int(n * split_cfg.train_ratio))
        n_val = max(1, int(n * split_cfg.validation_ratio))
        n_test = n - n_train - n_val
        if n_test < 1:
            raise ProcessingError(
                f"Insufficient rows ({n}) for non-empty train/validation/test splits"
            )

    train_df = ordered.iloc[:n_train].reset_index(drop=True)
    val_df = ordered.iloc[n_train : n_train + n_val].reset_index(drop=True)
    test_df = ordered.iloc[n_train + n_val : n_train + n_val + n_test].reset_index(drop=True)

    if train_df[timestamp_col].max() >= val_df[timestamp_col].min():
        raise DataValidationError("Chronological split overlap between train and validation")
    if val_df[timestamp_col].max() >= test_df[timestamp_col].min():
        raise DataValidationError("Chronological split overlap between validation and test")

    return train_df, val_df, test_df


def fit_training_statistics(
    train_df: pd.DataFrame,
    specs: list[FeatureSpec],
) -> dict[str, TrainingScalerStat]:
    """Compute feature mean/std/min/max strictly on the training split (zero leakage)."""
    stats: dict[str, TrainingScalerStat] = {}
    for spec in specs:
        vals = train_df[spec.name].to_numpy(dtype=np.float64)
        stats[spec.name] = TrainingScalerStat(
            mean=float(np.mean(vals)),
            std=float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0,
            min=float(np.min(vals)),
            max=float(np.max(vals)),
        )
    return stats


def summarize_split(
    split_name: str,
    df: pd.DataFrame,
    *,
    timestamp_col: str = "timestamp_start",
    target_col: str = "avg_power_kw",
    window_hours: int = 24,
    held_out: bool = False,
) -> SplitBoundaryInfo:
    """Compute summary boundary and target statistics for a split."""
    vals = df[target_col].to_numpy(dtype=np.float64)
    n_rows = int(len(df))
    return SplitBoundaryInfo(
        split_name=split_name,
        row_count=n_rows,
        complete_24h_windows=n_rows // window_hours,
        is_multiple_of_24h=(n_rows % window_hours == 0),
        start_timestamp=df[timestamp_col].min().strftime("%Y-%m-%d %H:%M:%S"),
        end_timestamp=df[timestamp_col].max().strftime("%Y-%m-%d %H:%M:%S"),
        held_out_for_final_evaluation_only=held_out,
        target_mean_kw=round(float(np.mean(vals)), 4),
        target_std_kw=round(float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0, 4),
        target_min_kw=round(float(np.min(vals)), 4),
        target_max_kw=round(float(np.max(vals)), 4),
    )
