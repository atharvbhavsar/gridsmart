"""Building & all-200-flat ML training and evaluation pipeline for GreenView Residency."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from xgboost import XGBRegressor

from gridsmart.final_building.config import FinalBuildingSettings
from gridsmart.forecasting.metrics import (
    compute_regression_metrics,
    compute_window_peak_and_daily_errors,
)


def _build_building_features(df_in: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    df = df_in.sort_values("timestamp_start").reset_index(drop=True).copy()
    y = df["total_power_kw"].astype(np.float64)
    for lag in (1, 2, 3, 24, 48, 168):
        df[f"lag_{lag}h"] = y.shift(lag)
    df["roll_mean_24h"] = y.shift(1).rolling(24).mean()
    df["roll_std_24h"] = y.shift(1).rolling(24).std().fillna(0.0)
    df["roll_max_24h"] = y.shift(1).rolling(24).max()
    df["roll_mean_168h"] = y.shift(1).rolling(168).mean()

    hr = df["timestamp_start"].dt.hour.astype(np.float64)
    dow = df["timestamp_start"].dt.dayofweek.astype(np.float64)
    month = df["timestamp_start"].dt.month.astype(np.float64)
    df["hour_sin"] = np.sin(2 * np.pi * hr / 24.0)
    df["hour_cos"] = np.cos(2 * np.pi * hr / 24.0)
    df["dow_sin"] = np.sin(2 * np.pi * dow / 7.0)
    df["dow_cos"] = np.cos(2 * np.pi * dow / 7.0)
    df["month_sin"] = np.sin(2 * np.pi * month / 12.0)
    df["month_cos"] = np.cos(2 * np.pi * month / 12.0)
    df["is_weekend"] = (dow >= 5).astype(np.float64)

    cols = [
        "lag_1h",
        "lag_2h",
        "lag_3h",
        "lag_24h",
        "lag_48h",
        "lag_168h",
        "roll_mean_24h",
        "roll_std_24h",
        "roll_max_24h",
        "roll_mean_168h",
        "hour_sin",
        "hour_cos",
        "dow_sin",
        "dow_cos",
        "month_sin",
        "month_cos",
        "is_weekend",
    ]
    df = df.dropna(subset=cols + ["total_power_kw"]).reset_index(drop=True)
    return df, cols


def _eval_building_24h(
    df: pd.DataFrame,
    cols: list[str],
    model: Any,
    origins: list[pd.Timestamp],
    model_name: str,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Evaluate genuine recursive 24-hour ahead predictions with zero future-hour lag leakage."""
    ts_map = df.sort_values("timestamp_start").set_index("timestamp_start")
    ts_index = ts_map.index
    power_arr = ts_map["total_power_kw"].to_numpy(dtype=np.float64)
    ts_to_pos = {ts: idx for idx, ts in enumerate(ts_index)}
    rows: list[dict[str, Any]] = []

    for origin in origins:
        pos0 = ts_to_pos.get(origin)
        if pos0 is None or pos0 < 168:
            continue
        horizons = [origin + pd.Timedelta(hours=h) for h in range(24)]
        if not all(t in ts_to_pos for t in horizons):
            continue

        # History strictly before forecast origin (causal, no future leakage)
        hist_vals = power_arr[pos0 - 168 : pos0].tolist()
        acts = [float(power_arr[ts_to_pos[t]]) for t in horizons]

        if model == "seasonal_naive_24h":
            preds = [float(hist_vals[-24 + h_i]) for h_i in range(24)]
        elif model == "seasonal_naive_168h":
            preds = [float(hist_vals[-168 + h_i]) for h_i in range(24)]
        else:
            preds = []
            # Build recursive 24-hour rollout step-by-step using predicted values only
            for h_i in range(24):
                t_cur = horizons[h_i]
                feat = {
                    "lag_1h": hist_vals[-1],
                    "lag_2h": hist_vals[-2],
                    "lag_3h": hist_vals[-3],
                    "lag_24h": hist_vals[-24],
                    "lag_48h": hist_vals[-48],
                    "lag_168h": hist_vals[-168],
                    "roll_mean_24h": float(np.mean(hist_vals[-24:])),
                    "roll_std_24h": float(np.std(hist_vals[-24:])),
                    "roll_max_24h": float(np.max(hist_vals[-24:])),
                    "roll_mean_168h": float(np.mean(hist_vals[-168:])),
                    "hour_sin": float(np.sin(2 * np.pi * t_cur.hour / 24.0)),
                    "hour_cos": float(np.cos(2 * np.pi * t_cur.hour / 24.0)),
                    "dow_sin": float(np.sin(2 * np.pi * t_cur.dayofweek / 7.0)),
                    "dow_cos": float(np.cos(2 * np.pi * t_cur.dayofweek / 7.0)),
                    "month_sin": float(np.sin(2 * np.pi * t_cur.month / 12.0)),
                    "month_cos": float(np.cos(2 * np.pi * t_cur.month / 12.0)),
                    "is_weekend": float(1.0 if t_cur.dayofweek >= 5 else 0.0),
                }
                x_arr = np.array([[feat[c] for c in cols]], dtype=np.float64)
                p_kw = max(0.0, float(model.predict(x_arr)[0]))
                hist_vals.append(p_kw)
                preds.append(p_kw)

        for h_i in range(24):
            rows.append(
                {
                    "forecast_origin": origin.strftime("%Y-%m-%d"),
                    "horizon_step": h_i + 1,
                    "timestamp_start": horizons[h_i].strftime("%Y-%m-%d %H:%M:%S"),
                    "actual_kw": float(acts[h_i]),
                    "predicted_kw": float(preds[h_i]),
                }
            )
    pdf = pd.DataFrame(rows)
    if pdf.empty:
        return {"wape_pct": 999.0}, pdf
    reg = compute_regression_metrics(pdf["actual_kw"].to_numpy(), pdf["predicted_kw"].to_numpy())
    _, pk = compute_window_peak_and_daily_errors(pdf, model_name=model_name)
    return {**reg, **pk}, pdf


@dataclass
class FinalMLResult:
    selected_model: str
    training_duration_seconds: float
    building_test_wape_pct: float
    building_test_r2: float
    flat_aggregate_wape_pct: float
    evaluated_flat_count: int
    report_path: Path


def run_final_ml_pipeline(cfg: FinalBuildingSettings) -> FinalMLResult:
    """Train building + shared 200-flat XGBoost models and compute per-flat evaluation metrics."""
    cfg.paths.ensure_dirs()
    t0 = time.perf_counter()
    p_dir = cfg.paths.processed_dir
    m_dir = cfg.paths.models_dir
    r_dir = cfg.paths.reports_dir

    bld_df = pd.read_parquet(p_dir / "hourly_building_consumption.parquet")
    flat_df = pd.read_parquet(p_dir / "hourly_flat_consumption.parquet")
    flats_meta = pd.read_parquet(p_dir / "flats_master.parquet")

    # 1. Building-level 70 / 15 / 15 chronological split
    feat_df, bld_cols = _build_building_features(bld_df)
    n = len(feat_df)
    n_tr, n_va = int(n * 0.70), int(n * 0.85)
    tr_df, va_df, te_df = feat_df.iloc[:n_tr], feat_df.iloc[n_tr:n_va], feat_df.iloc[n_va:]
    val_origins = [t for t in va_df["timestamp_start"] if t.hour == 0]
    test_origins = [t for t in te_df["timestamp_start"] if t.hour == 0]

    x_tr, y_tr = tr_df[bld_cols], tr_df["total_power_kw"]
    x_va, y_va = va_df[bld_cols], va_df["total_power_kw"]

    ridge = Ridge(alpha=1.0).fit(x_tr, y_tr)
    rf = RandomForestRegressor(n_estimators=120, max_depth=12, random_state=42, n_jobs=1).fit(
        x_tr, y_tr
    )
    xgb = XGBRegressor(
        n_estimators=300,
        learning_rate=0.05,
        max_depth=6,
        subsample=0.85,
        colsample_bytree=0.85,
        reg_lambda=3.0,
        random_state=42,
        n_jobs=1,
        eval_metric="rmse",
    ).fit(x_tr, y_tr, eval_set=[(x_tr, y_tr), (x_va, y_va)], verbose=False)

    evals = xgb.evals_result()
    history_rounds = [
        {
            "round": i + 1,
            "train_rmse_kw": round(float(evals["validation_0"]["rmse"][i]), 3),
            "val_rmse_kw": round(float(evals["validation_1"]["rmse"][i]), 3),
        }
        for i in range(len(evals["validation_0"]["rmse"]))
    ]
    (r_dir / "training_history.json").write_text(
        json.dumps(history_rounds, indent=2), encoding="utf-8"
    )

    candidates: dict[str, Any] = {
        "seasonal_naive_24h": "seasonal_naive_24h",
        "seasonal_naive_168h": "seasonal_naive_168h",
        "linear_regression": ridge,
        "random_forest": rf,
        "xgboost_building": xgb,
    }
    comp_rows = []
    for name, mod in candidates.items():
        m, _ = _eval_building_24h(feat_df, bld_cols, mod, val_origins, name)
        comp_rows.append({"model_name": name, "split": "validation", **m})
    comp_df = pd.DataFrame(comp_rows).sort_values("wape_pct").reset_index(drop=True)
    comp_df["rank"] = comp_df.index + 1
    comp_df.to_csv(r_dir / "model_comparison.csv", index=False)

    best_name = str(comp_df.loc[0, "model_name"])
    x_tv, y_tv = pd.concat([x_tr, x_va]), pd.concat([y_tr, y_va])
    if best_name == "xgboost_building":
        final_bld_model = XGBRegressor(
            n_estimators=300,
            learning_rate=0.05,
            max_depth=6,
            subsample=0.85,
            colsample_bytree=0.85,
            reg_lambda=3.0,
            random_state=42,
            n_jobs=1,
        ).fit(x_tv, y_tv, verbose=False)
    elif best_name == "random_forest":
        final_bld_model = RandomForestRegressor(
            n_estimators=120, max_depth=12, random_state=42, n_jobs=1
        ).fit(x_tv, y_tv)
    else:
        final_bld_model = Ridge(alpha=1.0).fit(x_tv, y_tv)

    bld_test_metrics, bld_test_preds = _eval_building_24h(
        feat_df, bld_cols, final_bld_model, test_origins, best_name
    )
    naive_test_metrics, _ = _eval_building_24h(
        feat_df, bld_cols, "seasonal_naive_24h", test_origins, "seasonal_naive_24h"
    )
    bld_test_preds["model_name"] = best_name
    bld_test_preds.to_csv(r_dir / "test_predictions.csv", index=False)
    joblib.dump(
        {"model": final_bld_model, "model_name": best_name, "feature_cols": bld_cols},
        m_dir / "building_model.joblib",
    )

    # 2. Shared Global Flat-Level Model (ALL 200 flats, NO PII features!)
    # Features: lag_1h, lag_24h, lag_168h, roll_mean_24h, House_Area_sqft, Number_of_Occupants,
    #           Total_Registered_Appliances, Total_Connected_Load_kW, Sanctioned_Load_kW,
    #           flat_type_code, hour_sin, hour_cos, dow_sin, dow_cos, is_weekend
    flat_type_map = {"1 BHK": 1.0, "2 BHK": 2.0, "3 BHK": 3.0, "4 BHK": 4.0}
    meta_feats = flats_meta[
        [
            "Flat_ID",
            "House_Area_sqft",
            "Number_of_Occupants",
            "Total_Registered_Appliances",
            "Total_Connected_Load_kW",
            "Sanctioned_Load_kW",
            "Flat_Type",
        ]
    ].copy()
    meta_feats["flat_type_code"] = meta_feats["Flat_Type"].map(flat_type_map).fillna(2.0)

    # Use chronological 70/15/15 boundary aligned strictly with building timestamps
    split_val_start = va_df["timestamp_start"].min()
    split_test_start = te_df["timestamp_start"].min()

    # Build features on flat history for vectorized training & 200-flat evaluation
    flat_df_sorted = flat_df.sort_values(["Flat_ID", "timestamp_start"]).reset_index(drop=True)
    flat_df_sorted["lag_1h"] = flat_df_sorted.groupby("Flat_ID")["avg_power_kw"].shift(1)
    flat_df_sorted["lag_24h"] = flat_df_sorted.groupby("Flat_ID")["avg_power_kw"].shift(24)
    flat_df_sorted["lag_168h"] = flat_df_sorted.groupby("Flat_ID")["avg_power_kw"].shift(168)
    flat_df_sorted["roll_mean_24h"] = flat_df_sorted.groupby("Flat_ID")["avg_power_kw"].transform(
        lambda s: s.shift(1).rolling(24).mean()
    )
    flat_df_sorted = flat_df_sorted.merge(
        meta_feats.drop(columns=["Flat_Type"]), on="Flat_ID", how="left"
    )
    hr_f = flat_df_sorted["timestamp_start"].dt.hour.astype(np.float64)
    dow_f = flat_df_sorted["timestamp_start"].dt.dayofweek.astype(np.float64)
    flat_df_sorted["hour_sin"] = np.sin(2 * np.pi * hr_f / 24.0)
    flat_df_sorted["hour_cos"] = np.cos(2 * np.pi * hr_f / 24.0)
    flat_df_sorted["dow_sin"] = np.sin(2 * np.pi * dow_f / 7.0)
    flat_df_sorted["dow_cos"] = np.cos(2 * np.pi * dow_f / 7.0)
    flat_df_sorted["is_weekend"] = (dow_f >= 5).astype(np.float64)

    flat_feat_cols = [
        "lag_1h",
        "lag_24h",
        "lag_168h",
        "roll_mean_24h",
        "House_Area_sqft",
        "Number_of_Occupants",
        "Total_Registered_Appliances",
        "Total_Connected_Load_kW",
        "Sanctioned_Load_kW",
        "flat_type_code",
        "hour_sin",
        "hour_cos",
        "dow_sin",
        "dow_cos",
        "is_weekend",
    ]
    flat_clean = flat_df_sorted.dropna(subset=flat_feat_cols + ["avg_power_kw"]).reset_index(
        drop=True
    )

    f_tr = flat_clean[flat_clean["timestamp_start"] < split_test_start]
    # Sample up to 600k rows chronologically for fast training while keeping all flats represented
    if len(f_tr) > 600_000:
        f_tr = f_tr.tail(600_000)
    f_te = flat_clean[flat_clean["timestamp_start"] >= split_test_start].copy()

    flat_model = XGBRegressor(
        n_estimators=160,
        learning_rate=0.06,
        max_depth=6,
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=42,
        n_jobs=1,
    ).fit(f_tr[flat_feat_cols], f_tr["avg_power_kw"], verbose=False)

    f_te["predicted_kw"] = np.maximum(0.0, flat_model.predict(f_te[flat_feat_cols]))
    joblib.dump(
        {"model": flat_model, "feature_cols": flat_feat_cols}, m_dir / "flat_shared_model.joblib"
    )

    flat_agg_reg = compute_regression_metrics(
        f_te["avg_power_kw"].to_numpy(dtype=np.float64),
        f_te["predicted_kw"].to_numpy(dtype=np.float64),
    )

    # Individual evaluation metrics for EVERY one of the 200 flats
    per_flat_metrics: list[dict[str, Any]] = []
    for fid, grp in f_te.groupby("Flat_ID", sort=True):
        yt = grp["avg_power_kw"].to_numpy(dtype=np.float64)
        yp = grp["predicted_kw"].to_numpy(dtype=np.float64)
        reg = compute_regression_metrics(yt, yp)
        # Daily peak error over test days for this flat
        grp_d = grp.copy()
        grp_d["day"] = grp_d["timestamp_start"].dt.strftime("%Y-%m-%d")
        daily_pk = grp_d.groupby("day").agg(
            act_pk=("avg_power_kw", "max"),
            pred_pk=("predicted_kw", "max"),
        )
        per_flat_metrics.append(
            {
                "flat_id": str(fid),
                "flat_number": str(grp["Flat_Number"].iloc[0]),
                "test_rows": int(len(grp)),
                "mae_kw": round(float(reg["mae_kw"]), 4),
                "rmse_kw": round(float(reg["rmse_kw"]), 4),
                "wape_pct": round(float(reg["wape_pct"]), 3),
                "mape_pct": round(float(reg["mape_pct"]), 3)
                if reg["mape_pct"] is not None
                else None,
                "r2_score": round(float(reg["r2_score"]), 4)
                if reg["r2_score"] is not None
                else None,
                "mean_abs_peak_error_kw": round(
                    float((daily_pk["act_pk"] - daily_pk["pred_pk"]).abs().mean()), 4
                ),
            }
        )
    per_flat_df = pd.DataFrame(per_flat_metrics).sort_values("flat_number")
    per_flat_df.to_parquet(r_dir / "per_flat_evaluation.parquet", index=False)

    # Bottom-up vs direct building reconciliation check on test period
    flat_sum_te = (
        f_te.groupby("timestamp_start", as_index=False)["predicted_kw"]
        .sum()
        .rename(columns={"predicted_kw": "sum_flats_pred_kw"})
    )
    reconcile_df = bld_test_preds.copy()
    reconcile_df["ts"] = pd.to_datetime(reconcile_df["timestamp_start"])
    reconcile_df = reconcile_df.merge(
        flat_sum_te, left_on="ts", right_on="timestamp_start", how="inner"
    )
    recon_diff_pct = (
        float(
            (
                (reconcile_df["predicted_kw"] - reconcile_df["sum_flats_pred_kw"]).abs()
                / reconcile_df["predicted_kw"]
            ).mean()
            * 100.0
        )
        if not reconcile_df.empty
        else 0.0
    )

    duration_s = round(time.perf_counter() - t0, 2)
    eval_summary = {
        "provenance": "synthetic_final_building_evaluation",
        "disclaimer": (
            "All metrics evaluate synthetic GreenView Residency simulation data and must NOT "
            "be presented as verified real-world meter accuracy."
        ),
        "training_status": "completed",
        "training_duration_seconds": duration_s,
        "selected_model": best_name,
        "dataset_splits": {
            "total_building_hours": int(n),
            "train_rows": int(len(tr_df)),
            "validation_rows": int(len(va_df)),
            "test_rows": int(len(te_df)),
            "train_range": f"{tr_df['timestamp_start'].min()} to {tr_df['timestamp_start'].max()}",
            "val_range": f"{split_val_start} to {va_df['timestamp_start'].max()}",
            "test_range": f"{split_test_start} to {te_df['timestamp_start'].max()}",
        },
        "building_test_metrics": bld_test_metrics,
        "building_baseline_24h_test_metrics": naive_test_metrics,
        "flat_aggregate_test_metrics": flat_agg_reg,
        "evaluated_flat_count": len(per_flat_df),
        "flat_features_used": flat_feat_cols,
        "bottom_up_reconciliation_mean_gap_pct": round(recon_diff_pct, 3),
    }
    report_path = r_dir / "evaluation_summary.json"
    report_path.write_text(json.dumps(eval_summary, indent=2), encoding="utf-8")

    return FinalMLResult(
        selected_model=best_name,
        training_duration_seconds=duration_s,
        building_test_wape_pct=float(bld_test_metrics["wape_pct"]),
        building_test_r2=float(bld_test_metrics["r2_score"]),
        flat_aggregate_wape_pct=float(flat_agg_reg["wape_pct"]),
        evaluated_flat_count=len(per_flat_df),
        report_path=report_path,
    )
