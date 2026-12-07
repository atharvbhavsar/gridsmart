"""Forecasting accuracy, peak error, and explicit undefined-metric calculations."""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel

from gridsmart.exceptions import DataValidationError


class ForecastMetricsSummary(BaseModel):
    """Comprehensive accuracy and peak-demand evaluation metrics."""

    model_name: str
    sample_count: int
    window_count: int
    mae_kw: float
    mse_kw2: float
    rmse_kw: float
    mape_pct: float | None
    mape_status: str
    wape_pct: float | None
    wape_status: str
    r2_score: float | None
    r2_status: str
    mean_abs_peak_magnitude_error_kw: float
    mean_signed_peak_magnitude_error_kw: float
    mean_peak_magnitude_pct_error: float | None
    peak_pct_status: str
    mean_abs_peak_timing_error_hours: float
    exact_peak_hour_match_pct: float
    training_time_seconds: float
    inference_time_seconds: float


def compute_regression_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> dict[str, object]:
    """Compute MAE, MSE, RMSE, MAPE, WAPE, and R2 with explicit undefined guards."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_pred, dtype=np.float64)

    if yt.shape != yp.shape or yt.size == 0:
        raise DataValidationError("y_true and y_pred must be non-empty arrays of identical shape")
    if not (np.isfinite(yt).all() and np.isfinite(yp).all()):
        raise DataValidationError("y_true and y_pred must not contain NaN or infinite values")

    errors = yp - yt
    abs_errors = np.abs(errors)
    sq_errors = errors**2

    mae = float(np.mean(abs_errors))
    mse = float(np.mean(sq_errors))
    rmse = float(np.sqrt(mse))

    if (yt == 0.0).any():
        mape: float | None = None
        mape_status = f"undefined_{int((yt == 0.0).sum())}_zero_actuals"
    else:
        mape = float(np.mean(abs_errors / np.abs(yt)) * 100.0)
        mape_status = "defined"

    denom_wape = float(np.sum(np.abs(yt)))
    if denom_wape == 0.0:
        wape: float | None = None
        wape_status = "undefined_zero_total_actual"
    else:
        wape = float((np.sum(abs_errors) / denom_wape) * 100.0)
        wape_status = "defined"

    ss_tot = float(np.sum((yt - np.mean(yt)) ** 2))
    if ss_tot == 0.0:
        r2: float | None = None
        r2_status = "undefined_zero_target_variance"
    else:
        ss_res = float(np.sum(sq_errors))
        r2 = float(1.0 - (ss_res / ss_tot))
        r2_status = "defined"

    return {
        "mae_kw": mae,
        "mse_kw2": mse,
        "rmse_kw": rmse,
        "mape_pct": mape,
        "mape_status": mape_status,
        "wape_pct": wape,
        "wape_status": wape_status,
        "r2_score": r2,
        "r2_status": r2_status,
    }


def compute_window_peak_and_daily_errors(
    pred_df: pd.DataFrame,
    *,
    model_name: str,
    horizon_hours: int = 24,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Compute per-24h-window daily errors, peak magnitude error, and peak timing error."""
    if pred_df.empty:
        raise DataValidationError("Prediction DataFrame is empty")

    required_cols = {"forecast_origin", "timestamp_start", "actual_kw", "predicted_kw"}
    if not required_cols.issubset(pred_df.columns):
        raise DataValidationError(f"Missing required prediction columns: {required_cols}")

    daily_rows: list[dict[str, object]] = []
    for origin, grp in pred_df.groupby("forecast_origin", sort=True):
        grp_sorted = grp.sort_values("timestamp_start")
        if len(grp_sorted) != horizon_hours:
            raise DataValidationError(
                f"Forecast window {origin} has {len(grp_sorted)} hours, expected {horizon_hours}"
            )
        yt = grp_sorted["actual_kw"].to_numpy(dtype=np.float64)
        yp = grp_sorted["predicted_kw"].to_numpy(dtype=np.float64)
        reg = compute_regression_metrics(yt, yp)

        actual_idx = int(np.argmax(yt))
        pred_idx = int(np.argmax(yp))
        actual_peak_kw = float(yt[actual_idx])
        pred_peak_kw = float(yp[pred_idx])
        actual_peak_hour = int(pd.Timestamp(grp_sorted.iloc[actual_idx]["timestamp_start"]).hour)
        pred_peak_hour = int(pd.Timestamp(grp_sorted.iloc[pred_idx]["timestamp_start"]).hour)

        signed_peak_err = pred_peak_kw - actual_peak_kw
        abs_peak_err = abs(signed_peak_err)
        peak_pct_err = (abs_peak_err / actual_peak_kw * 100.0) if actual_peak_kw > 0.0 else None
        timing_err_h = abs(pred_peak_hour - actual_peak_hour)

        daily_rows.append(
            {
                "model_name": model_name,
                "forecast_origin": origin,
                "mae_kw": reg["mae_kw"],
                "rmse_kw": reg["rmse_kw"],
                "wape_pct": reg["wape_pct"],
                "mape_pct": reg["mape_pct"],
                "actual_peak_kw": actual_peak_kw,
                "predicted_peak_kw": pred_peak_kw,
                "signed_peak_magnitude_error_kw": signed_peak_err,
                "abs_peak_magnitude_error_kw": abs_peak_err,
                "peak_magnitude_pct_error": peak_pct_err,
                "actual_peak_hour": actual_peak_hour,
                "predicted_peak_hour": pred_peak_hour,
                "abs_peak_timing_error_hours": timing_err_h,
            }
        )

    daily_df = pd.DataFrame.from_records(daily_rows)
    pct_series = daily_df["peak_magnitude_pct_error"].dropna()
    if len(pct_series) == len(daily_df):
        mean_peak_pct: float | None = float(pct_series.mean())
        peak_pct_status = "defined"
    else:
        mean_peak_pct = None
        peak_pct_status = "undefined_zero_peak_actual"

    peak_summary = {
        "window_count": int(len(daily_df)),
        "mean_abs_peak_magnitude_error_kw": float(daily_df["abs_peak_magnitude_error_kw"].mean()),
        "mean_signed_peak_magnitude_error_kw": float(
            daily_df["signed_peak_magnitude_error_kw"].mean()
        ),
        "mean_peak_magnitude_pct_error": mean_peak_pct,
        "peak_pct_status": peak_pct_status,
        "mean_abs_peak_timing_error_hours": float(daily_df["abs_peak_timing_error_hours"].mean()),
        "exact_peak_hour_match_pct": float(
            (daily_df["abs_peak_timing_error_hours"] == 0).mean() * 100.0
        ),
    }
    return daily_df, peak_summary


def compute_hourly_errors(pred_df: pd.DataFrame, *, model_name: str) -> pd.DataFrame:
    """Compute MAE, RMSE, WAPE, and mean residual grouped by hour of day (0..23)."""
    work = pred_df.copy()
    work["hour_of_day"] = pd.to_datetime(work["timestamp_start"]).dt.hour

    rows: list[dict[str, object]] = []
    for hour, grp in work.groupby("hour_of_day", sort=True):
        yt = grp["actual_kw"].to_numpy(dtype=np.float64)
        yp = grp["predicted_kw"].to_numpy(dtype=np.float64)
        reg = compute_regression_metrics(yt, yp)
        rows.append(
            {
                "model_name": model_name,
                "hour_of_day": int(hour),
                "sample_count": int(len(grp)),
                "mae_kw": reg["mae_kw"],
                "rmse_kw": reg["rmse_kw"],
                "wape_pct": reg["wape_pct"],
                "mape_pct": reg["mape_pct"],
                "mean_residual_kw": float(np.mean(yt - yp)),
            }
        )
    return pd.DataFrame.from_records(rows)
