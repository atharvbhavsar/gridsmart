"""Leak-free recursive 24-hour walk-forward evaluator."""

from __future__ import annotations

import time

import numpy as np
import pandas as pd

from gridsmart.exceptions import DataValidationError, ProcessingError
from gridsmart.features.config import FeatureSettings
from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.metrics import (
    ForecastMetricsSummary,
    compute_hourly_errors,
    compute_regression_metrics,
    compute_window_peak_and_daily_errors,
)
from gridsmart.forecasting.models import ForecastModel


def extract_complete_daily_origins(
    eval_df: pd.DataFrame,
    *,
    timestamp_col: str = "timestamp_start",
    horizon_hours: int = 24,
) -> list[pd.Timestamp]:
    """Identify complete consecutive 24-hour forecast origins inside an evaluation split."""
    if eval_df.empty:
        raise ProcessingError("Evaluation split is empty")

    ts = pd.to_datetime(eval_df[timestamp_col]).sort_values().reset_index(drop=True)
    if len(ts) % horizon_hours != 0:
        raise DataValidationError(
            f"Evaluation split length ({len(ts)}) is not a multiple of {horizon_hours} hours"
        )

    origins: list[pd.Timestamp] = []
    for start_idx in range(0, len(ts), horizon_hours):
        window_ts = ts.iloc[start_idx : start_idx + horizon_hours]
        expected = pd.date_range(window_ts.iloc[0], periods=horizon_hours, freq="1h")
        if not window_ts.reset_index(drop=True).equals(pd.Series(expected)):
            raise DataValidationError(
                "Non-consecutive timestamps detected inside 24h window starting "
                f"{window_ts.iloc[0]}"
            )
        origins.append(pd.Timestamp(window_ts.iloc[0]))
    return origins


def walk_forward_24h_forecast(
    model: ForecastModel,
    *,
    history_df: pd.DataFrame,
    forecast_origins: list[pd.Timestamp],
    feature_settings: FeatureSettings,
    feature_schema: FeatureSchema,
    horizon_hours: int = 24,
) -> pd.DataFrame:
    """Generate complete recursive 24-hour forecasts from identical forecast origins.

    At each origin ``t0``, ONLY observations strictly earlier than ``t0`` enter
    the initial history buffer. Future actual observations ``>= t0`` never enter
    forecasting features; steps ``k = 1..horizon_hours-1`` feed the model's own
    predictions back as lags and rolling window inputs.
    """
    if not forecast_origins:
        raise ProcessingError("forecast_origins must not be empty")

    ts_col = feature_settings.dataset.timestamp_column
    target_col = feature_settings.dataset.target_column
    max_lookback = feature_schema.max_lookback_hours

    work = history_df.copy()
    work[ts_col] = pd.to_datetime(work[ts_col])
    work = work.sort_values(ts_col, kind="mergesort").reset_index(drop=True)

    full_grid = pd.date_range(work[ts_col].min(), work[ts_col].max(), freq="1h")
    grid_df = work.set_index(ts_col).reindex(full_grid)
    ts_to_pos = {ts: i for i, ts in enumerate(full_grid)}

    target_arr = grid_df[target_col].to_numpy(dtype=np.float64)
    include_q = feature_settings.features.include_quality_lags
    if include_q:
        q_comp = grid_df["is_complete_hour"].astype(np.float64).to_numpy()
        q_ratio = grid_df["completeness_ratio"].astype(np.float64).to_numpy()
        q_imp = grid_df["imputed_cell_count"].astype(np.float64).to_numpy()
        q_dst = grid_df["dst_adjusted_intervals"].astype(np.float64).to_numpy()

    m = len(forecast_origins)
    buf = np.full((m, max_lookback + horizon_hours), np.nan, dtype=np.float64)
    q_comp_buf = np.ones((m, 24 + horizon_hours), dtype=np.float64)
    q_ratio_buf = np.ones((m, 24 + horizon_hours), dtype=np.float64)
    q_imp_buf = np.zeros((m, 24 + horizon_hours), dtype=np.float64)
    q_dst_buf = np.zeros((m, 24 + horizon_hours), dtype=np.float64)

    actual_targets = np.full((m, horizon_hours), np.nan, dtype=np.float64)

    for idx_m, origin in enumerate(forecast_origins):
        if origin not in ts_to_pos:
            raise DataValidationError(f"Forecast origin {origin} not found in hourly grid")
        p0 = ts_to_pos[origin]
        if p0 < max_lookback:
            raise DataValidationError(
                f"Origin {origin} lacks {max_lookback} hours of history (only {p0} available)"
            )
        if p0 + horizon_hours > len(full_grid):
            raise DataValidationError(f"Origin {origin} lacks {horizon_hours} future target rows")

        hist_slice = target_arr[p0 - max_lookback : p0]
        if not np.isfinite(hist_slice).all():
            raise DataValidationError(f"Historical window before {origin} contains NaN/inf")
        buf[idx_m, :max_lookback] = hist_slice
        actual_targets[idx_m, :] = target_arr[p0 : p0 + horizon_hours]

        if include_q:
            q_comp_buf[idx_m, :24] = q_comp[p0 - 24 : p0]
            q_ratio_buf[idx_m, :24] = q_ratio[p0 - 24 : p0]
            q_imp_buf[idx_m, :24] = q_imp[p0 - 24 : p0]
            q_dst_buf[idx_m, :24] = q_dst[p0 - 24 : p0]

    lags = sorted(feature_settings.features.lag_hours)
    rolling_wins = sorted(feature_settings.features.rolling_windows_hours)
    include_cyc = feature_settings.features.include_cyclical

    predictions = np.empty((m, horizon_hours), dtype=np.float64)
    step_timestamps: list[pd.DatetimeIndex] = []

    for k in range(horizon_hours):
        step_ts = pd.DatetimeIndex([origin + pd.Timedelta(hours=k) for origin in forecast_origins])
        step_timestamps.append(step_ts)

        cur_pos = max_lookback + k
        feat_dict: dict[str, np.ndarray] = {}

        hours = step_ts.hour.to_numpy(dtype=np.int32)
        dows = step_ts.dayofweek.to_numpy(dtype=np.int32)
        months = step_ts.month.to_numpy(dtype=np.int32)
        weekends = (dows >= 5).astype(np.int32)

        feat_dict["hour_of_day"] = hours
        feat_dict["day_of_week"] = dows
        feat_dict["month"] = months
        feat_dict["is_weekend"] = weekends

        if include_cyc:
            feat_dict["hour_sin"] = np.sin(2.0 * np.pi * hours / 24.0)
            feat_dict["hour_cos"] = np.cos(2.0 * np.pi * hours / 24.0)
            feat_dict["dow_sin"] = np.sin(2.0 * np.pi * dows / 7.0)
            feat_dict["dow_cos"] = np.cos(2.0 * np.pi * dows / 7.0)

        for lag in lags:
            feat_dict[f"lag_{lag}h"] = buf[:, cur_pos - lag]

        for win in rolling_wins:
            w_slice = buf[:, cur_pos - win : cur_pos]
            feat_dict[f"rolling_mean_{win}h"] = np.mean(w_slice, axis=1)
            feat_dict[f"rolling_std_{win}h"] = np.std(w_slice, axis=1, ddof=1)
            feat_dict[f"rolling_min_{win}h"] = np.min(w_slice, axis=1)
            feat_dict[f"rolling_max_{win}h"] = np.max(w_slice, axis=1)

        if include_q:
            q_pos = 24 + k
            feat_dict["lag_1h_is_complete_hour"] = q_comp_buf[:, q_pos - 1].astype(np.int32)
            feat_dict["lag_1h_completeness_ratio"] = q_ratio_buf[:, q_pos - 1]
            feat_dict["lag_1h_imputed_cell_count"] = q_imp_buf[:, q_pos - 1].astype(np.int32)
            feat_dict["lag_1h_dst_adjusted_intervals"] = q_dst_buf[:, q_pos - 1].astype(np.int32)
            feat_dict["rolling_24h_imputed_cells"] = np.sum(
                q_imp_buf[:, q_pos - 24 : q_pos], axis=1
            )
            feat_dict["rolling_24h_complete_hours"] = np.sum(
                q_comp_buf[:, q_pos - 24 : q_pos], axis=1
            )

        x_step = pd.DataFrame(feat_dict)[feature_schema.feature_names]
        y_hat_k = model.predict(x_step)
        predictions[:, k] = y_hat_k
        buf[:, cur_pos] = y_hat_k

    # Flatten into tidy prediction table sorted chronologically
    records: list[dict[str, object]] = []
    for idx_m, origin in enumerate(forecast_origins):
        for k in range(horizon_hours):
            ts_val = step_timestamps[k][idx_m]
            actual_val = float(actual_targets[idx_m, k])
            pred_val = float(predictions[idx_m, k])
            records.append(
                {
                    "model_name": model.model_name,
                    "forecast_origin": origin,
                    "horizon_step": k + 1,
                    "timestamp_start": ts_val,
                    "actual_kw": actual_val,
                    "predicted_kw": pred_val,
                    "residual_kw": actual_val - pred_val,
                }
            )
    return pd.DataFrame.from_records(records)


def train_and_evaluate_model(
    model: ForecastModel,
    *,
    train_df: pd.DataFrame,
    history_df: pd.DataFrame,
    forecast_origins: list[pd.Timestamp],
    feature_settings: FeatureSettings,
    feature_schema: FeatureSchema,
    horizon_hours: int = 24,
) -> tuple[
    ForecastModel,
    ForecastMetricsSummary,
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
]:
    """Train a candidate model strictly on train_df and run 24h walk-forward evaluation."""
    x_train = train_df[feature_schema.feature_names]
    y_train = train_df[feature_schema.target_column]

    t_train_start = time.perf_counter()
    model.fit(x_train, y_train)
    train_time = time.perf_counter() - t_train_start

    t_inf_start = time.perf_counter()
    pred_df = walk_forward_24h_forecast(
        model,
        history_df=history_df,
        forecast_origins=forecast_origins,
        feature_settings=feature_settings,
        feature_schema=feature_schema,
        horizon_hours=horizon_hours,
    )
    inf_time = time.perf_counter() - t_inf_start

    reg = compute_regression_metrics(
        pred_df["actual_kw"].to_numpy(), pred_df["predicted_kw"].to_numpy()
    )
    daily_df, peak_summary = compute_window_peak_and_daily_errors(
        pred_df, model_name=model.model_name, horizon_hours=horizon_hours
    )
    hourly_df = compute_hourly_errors(pred_df, model_name=model.model_name)

    summary = ForecastMetricsSummary(
        model_name=model.model_name,
        sample_count=int(len(pred_df)),
        window_count=int(peak_summary["window_count"]),
        mae_kw=float(reg["mae_kw"]),
        mse_kw2=float(reg["mse_kw2"]),
        rmse_kw=float(reg["rmse_kw"]),
        mape_pct=reg["mape_pct"],
        mape_status=str(reg["mape_status"]),
        wape_pct=reg["wape_pct"],
        wape_status=str(reg["wape_status"]),
        r2_score=reg["r2_score"],
        r2_status=str(reg["r2_status"]),
        mean_abs_peak_magnitude_error_kw=float(peak_summary["mean_abs_peak_magnitude_error_kw"]),
        mean_signed_peak_magnitude_error_kw=float(
            peak_summary["mean_signed_peak_magnitude_error_kw"]
        ),
        mean_peak_magnitude_pct_error=peak_summary["mean_peak_magnitude_pct_error"],
        peak_pct_status=str(peak_summary["peak_pct_status"]),
        mean_abs_peak_timing_error_hours=float(peak_summary["mean_abs_peak_timing_error_hours"]),
        exact_peak_hour_match_pct=float(peak_summary["exact_peak_hour_match_pct"]),
        training_time_seconds=round(float(train_time), 4),
        inference_time_seconds=round(float(inf_time), 4),
    )
    return model, summary, pred_df, daily_df, hourly_df
