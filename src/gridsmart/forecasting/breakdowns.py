"""Subgroup accuracy analysis across horizon steps, day types, and meteorological seasons."""

from __future__ import annotations

import numpy as np
import pandas as pd

from gridsmart.exceptions import DataValidationError
from gridsmart.forecasting.metrics import compute_regression_metrics

_SEASON_ORDER = ["Winter", "Spring", "Summer", "Autumn"]
_MONTH_TO_SEASON: dict[int, str] = {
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


def _evaluate_group_rows(
    df: pd.DataFrame,
    group_col: str,
    model_name: str,
    group_order: list[object] | None = None,
) -> pd.DataFrame:
    if df.empty:
        raise DataValidationError("Prediction DataFrame is empty")

    rows: list[dict[str, object]] = []
    present_keys = list(df.groupby(group_col, sort=True).groups.keys())
    if group_order is not None:
        ordered_keys = [k for k in group_order if k in present_keys]
    else:
        ordered_keys = sorted(present_keys)

    for key in ordered_keys:
        grp = df[df[group_col] == key]
        yt = grp["actual_kw"].to_numpy(dtype=np.float64)
        yp = grp["predicted_kw"].to_numpy(dtype=np.float64)
        reg = compute_regression_metrics(yt, yp)
        rows.append(
            {
                "model_name": model_name,
                group_col: key,
                "sample_count": int(len(grp)),
                "mae_kw": reg["mae_kw"],
                "mse_kw2": reg["mse_kw2"],
                "rmse_kw": reg["rmse_kw"],
                "wape_pct": reg["wape_pct"],
                "wape_status": reg["wape_status"],
                "mape_pct": reg["mape_pct"],
                "mape_status": reg["mape_status"],
                "r2_score": reg["r2_score"],
                "r2_status": reg["r2_status"],
                "mean_residual_kw": float(np.mean(yt - yp)),
            }
        )
    return pd.DataFrame.from_records(rows)


def compute_horizon_errors(pred_df: pd.DataFrame, *, model_name: str) -> pd.DataFrame:
    """Compute forecasting error metrics grouped by horizon lead step (1..H)."""
    if "horizon_step" not in pred_df.columns:
        raise DataValidationError("Prediction DataFrame missing required column 'horizon_step'")
    return _evaluate_group_rows(pred_df, "horizon_step", model_name)


def compute_day_type_errors(pred_df: pd.DataFrame, *, model_name: str) -> pd.DataFrame:
    """Compute forecasting error metrics separately for Weekday vs Weekend hours."""
    if "timestamp_start" not in pred_df.columns:
        raise DataValidationError("Prediction DataFrame missing required column 'timestamp_start'")
    work = pred_df.copy()
    dow = pd.to_datetime(work["timestamp_start"]).dt.dayofweek
    work["day_type"] = np.where(dow >= 5, "Weekend", "Weekday")
    return _evaluate_group_rows(work, "day_type", model_name, group_order=["Weekday", "Weekend"])


def compute_seasonal_errors(pred_df: pd.DataFrame, *, model_name: str) -> pd.DataFrame:
    """Compute forecasting error metrics grouped by meteorological season."""
    if "timestamp_start" not in pred_df.columns:
        raise DataValidationError("Prediction DataFrame missing required column 'timestamp_start'")
    work = pred_df.copy()
    months = pd.to_datetime(work["timestamp_start"]).dt.month
    work["season"] = months.map(_MONTH_TO_SEASON)
    return _evaluate_group_rows(work, "season", model_name, group_order=_SEASON_ORDER)
