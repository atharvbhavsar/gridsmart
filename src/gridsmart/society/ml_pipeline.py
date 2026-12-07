"""Separate ML training & evaluation pipeline for GreenView Residency (Environment B)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from xgboost import XGBRegressor

from gridsmart.forecasting.metrics import (
    compute_regression_metrics,
    compute_window_peak_and_daily_errors,
)
from gridsmart.society.config import DemoSocietySettings


def _compute_metrics_summary(pred_df: pd.DataFrame, model_name: str = "model") -> dict[str, Any]:
    reg = compute_regression_metrics(
        pred_df["actual_kw"].to_numpy(dtype=np.float64),
        pred_df["predicted_kw"].to_numpy(dtype=np.float64),
    )
    _, peak = compute_window_peak_and_daily_errors(pred_df, model_name=model_name)
    return {**reg, **peak}


def _build_calendar_and_lag_features(
    series_df: pd.DataFrame,
    target_col: str,
    weather_df: pd.DataFrame,
    occ_df: pd.DataFrame,
) -> tuple[pd.DataFrame, list[str]]:
    """Build strictly causal lag, rolling, calendar, weather, and occupancy features."""
    df = series_df.sort_values("timestamp_start").reset_index(drop=True).copy()
    w = weather_df.copy()
    w["timestamp_start"] = pd.to_datetime(w["Timestamp"])
    o = occ_df.copy()
    o["timestamp_start"] = pd.to_datetime(o["Timestamp"])

    df = df.merge(
        w[["timestamp_start", "Temperature_C", "Humidity_Pct"]], on="timestamp_start", how="left"
    )
    df = df.merge(
        o[["timestamp_start", "Estimated_Home_Occupancy_Ratio"]], on="timestamp_start", how="left"
    )

    y = df[target_col].astype(np.float64)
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

    feature_cols = [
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
        "Temperature_C",
        "Humidity_Pct",
        "Estimated_Home_Occupancy_Ratio",
    ]
    df = df.dropna(subset=feature_cols + [target_col]).reset_index(drop=True)
    return df, feature_cols


def _eval_24h_origins(
    df: pd.DataFrame,
    target_col: str,
    feature_cols: list[str],
    model: Any,
    origins: list[pd.Timestamp],
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Evaluate complete 24-hour forecasts on chronological 00:00 origins."""
    ts_map = df.set_index("timestamp_start")
    rows: list[dict[str, Any]] = []
    for origin in origins:
        horizon_ts = [origin + pd.Timedelta(hours=h) for h in range(24)]
        if not all(t in ts_map.index for t in horizon_ts):
            continue
        sub = ts_map.loc[horizon_ts]
        if isinstance(model, str) and model == "seasonal_naive_24h":
            preds = sub["lag_24h"].to_numpy(dtype=np.float64)
        elif isinstance(model, str) and model == "seasonal_naive_168h":
            preds = sub["lag_168h"].to_numpy(dtype=np.float64)
        else:
            preds = np.maximum(0.0, model.predict(sub[feature_cols]))
        actuals = sub[target_col].to_numpy(dtype=np.float64)
        for h_idx in range(24):
            rows.append(
                {
                    "forecast_origin": origin.strftime("%Y-%m-%d"),
                    "horizon_step": h_idx + 1,
                    "timestamp_start": horizon_ts[h_idx].strftime("%Y-%m-%d %H:%M:%S"),
                    "actual_kw": float(actuals[h_idx]),
                    "predicted_kw": float(preds[h_idx]),
                }
            )
    pred_df = pd.DataFrame(rows)
    if pred_df.empty:
        return {"wape_pct": 999.0}, pred_df
    metrics = _compute_metrics_summary(
        pred_df, model_name=str(model) if isinstance(model, str) else "ml"
    )
    return metrics, pred_df


@dataclass
class SocietyMLResult:
    selected_model: str
    test_wape_pct: float
    test_rmse_kw: float
    test_r2: float
    building_wape_pct: dict[str, float]
    flat_shared_wape_pct: float
    model_path: Path
    report_path: Path


def run_society_ml_pipeline(cfg: DemoSocietySettings) -> SocietyMLResult:
    """Train & evaluate Society, Building, and shared Flat-level forecasting models."""
    cfg.paths.ensure_all_dirs()
    p_dir = cfg.paths.processed_dir
    m_dir = cfg.paths.models_dir
    r_dir = cfg.paths.reports_dir

    soc_df = pd.read_parquet(p_dir / "hourly_society_consumption.parquet")
    bld_df = pd.read_parquet(p_dir / "hourly_building_consumption.parquet")
    flat_df = pd.read_parquet(p_dir / "hourly_flat_consumption.parquet")
    flats_meta = pd.read_parquet(p_dir / "flats_master.parquet")
    weather_df = pd.read_parquet(p_dir / "weather_hourly.parquet")
    occ_df = pd.read_parquet(p_dir / "occupancy_hourly.parquet")

    # 1. Society-level 70 / 15 / 15 chronological split
    feat_df, feature_cols = _build_calendar_and_lag_features(
        soc_df, "total_power_kw", weather_df, occ_df
    )
    n = len(feat_df)
    n_train = int(n * 0.70)
    n_val = int(n * 0.85)
    train_df = feat_df.iloc[:n_train]
    val_df = feat_df.iloc[n_train:n_val]
    test_df = feat_df.iloc[n_val:]

    x_tr, y_tr = train_df[feature_cols], train_df["total_power_kw"]
    x_va, y_va = val_df[feature_cols], val_df["total_power_kw"]

    val_origins = [t for t in val_df["timestamp_start"] if t.hour == 0]
    test_origins = [t for t in test_df["timestamp_start"] if t.hour == 0]

    # Train candidate models
    ridge = Ridge(alpha=1.0).fit(x_tr, y_tr)
    rf = RandomForestRegressor(n_estimators=120, max_depth=12, random_state=42, n_jobs=-1).fit(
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
        "xgboost_society": xgb,
    }

    val_rows: list[dict[str, Any]] = []
    for name, mod in candidates.items():
        m, _ = _eval_24h_origins(feat_df, "total_power_kw", feature_cols, mod, val_origins)
        val_rows.append({"model_name": name, "split": "validation", **m})
    val_comp_df = pd.DataFrame(val_rows).sort_values("wape_pct").reset_index(drop=True)
    val_comp_df["rank"] = val_comp_df.index + 1

    best_name = str(val_comp_df.loc[0, "model_name"])
    # Refit best ML model on train+val for held-out test evaluation
    if best_name == "xgboost_society":
        final_model = XGBRegressor(
            n_estimators=300,
            learning_rate=0.05,
            max_depth=6,
            subsample=0.85,
            colsample_bytree=0.85,
            reg_lambda=3.0,
            random_state=42,
            n_jobs=1,
        ).fit(
            pd.concat([x_tr, x_va]),
            pd.concat([y_tr, y_va]),
            verbose=False,
        )
    elif best_name == "random_forest":
        final_model = RandomForestRegressor(
            n_estimators=120, max_depth=12, random_state=42, n_jobs=-1
        ).fit(pd.concat([x_tr, x_va]), pd.concat([y_tr, y_va]))
    else:
        final_model = Ridge(alpha=1.0).fit(pd.concat([x_tr, x_va]), pd.concat([y_tr, y_va]))

    test_metrics, test_pred_df = _eval_24h_origins(
        feat_df, "total_power_kw", feature_cols, final_model, test_origins
    )
    naive_test_metrics, _ = _eval_24h_origins(
        feat_df, "total_power_kw", feature_cols, "seasonal_naive_24h", test_origins
    )
    test_pred_df["model_name"] = best_name
    test_pred_df.to_csv(r_dir / "test_predictions.csv", index=False)
    val_comp_df.to_csv(r_dir / "model_comparison.csv", index=False)

    # Save society model bundle
    soc_model_path = m_dir / "society_model.joblib"
    joblib.dump(
        {"model": final_model, "model_name": best_name, "feature_cols": feature_cols},
        soc_model_path,
    )

    # 2. Building-level evaluation (Buildings A, B, C, D)
    bld_eval: dict[str, Any] = {}
    bld_models: dict[str, Any] = {}
    for b_id in sorted(bld_df["Building_ID"].unique()):
        sub_b = bld_df[bld_df["Building_ID"] == b_id].copy()
        bf_df, b_cols = _build_calendar_and_lag_features(
            sub_b, "total_power_kw", weather_df, occ_df
        )
        bn = len(bf_df)
        bn_tr = int(bn * 0.85)
        b_tr = bf_df.iloc[:bn_tr]
        b_te = bf_df.iloc[bn_tr:]
        b_mod = XGBRegressor(
            n_estimators=200, learning_rate=0.06, max_depth=5, random_state=42, n_jobs=1
        ).fit(b_tr[b_cols], b_tr["total_power_kw"], verbose=False)
        b_origins = [t for t in b_te["timestamp_start"] if t.hour == 0]
        bm, _ = _eval_24h_origins(bf_df, "total_power_kw", b_cols, b_mod, b_origins)
        bld_eval[b_id] = bm
        bld_models[b_id] = b_mod
    joblib.dump(
        {"models": bld_models, "feature_cols": feature_cols}, m_dir / "building_models.joblib"
    )

    # 3. Shared Flat-level model (uses permitted physical flat specs, NO PII)
    # Use last 120 days sampled cleanly across all 200 flats for fast shared training
    cutoff = flat_df["timestamp_start"].max() - pd.Timedelta(days=120)
    f_recent = flat_df[flat_df["timestamp_start"] >= cutoff].copy()
    f_recent = f_recent.sort_values(["Flat_ID", "timestamp_start"]).reset_index(drop=True)
    f_recent["lag_1h"] = f_recent.groupby("Flat_ID")["avg_power_kw"].shift(1)
    f_recent["lag_24h"] = f_recent.groupby("Flat_ID")["avg_power_kw"].shift(24)
    f_recent["lag_168h"] = f_recent.groupby("Flat_ID")["avg_power_kw"].shift(168)
    f_recent["roll_mean_24h"] = f_recent.groupby("Flat_ID")["avg_power_kw"].transform(
        lambda s: s.shift(1).rolling(24).mean()
    )
    f_recent = f_recent.merge(
        flats_meta[["Flat_ID", "Floor_Area_sqft", "Number_of_Occupants", "Sanctioned_Load_kW"]],
        on="Flat_ID",
        how="left",
    )
    w_tmp = weather_df.copy()
    w_tmp["timestamp_start"] = pd.to_datetime(w_tmp["Timestamp"])
    f_recent = f_recent.merge(
        w_tmp[["timestamp_start", "Temperature_C"]], on="timestamp_start", how="left"
    )
    hr_f = f_recent["timestamp_start"].dt.hour.astype(np.float64)
    f_recent["hour_sin"] = np.sin(2 * np.pi * hr_f / 24.0)
    f_recent["hour_cos"] = np.cos(2 * np.pi * hr_f / 24.0)
    f_recent["is_weekend"] = (f_recent["timestamp_start"].dt.dayofweek >= 5).astype(np.float64)

    flat_feat_cols = [
        "lag_1h",
        "lag_24h",
        "lag_168h",
        "roll_mean_24h",
        "Floor_Area_sqft",
        "Number_of_Occupants",
        "Sanctioned_Load_kW",
        "Temperature_C",
        "hour_sin",
        "hour_cos",
        "is_weekend",
    ]
    f_recent = f_recent.dropna(subset=flat_feat_cols + ["avg_power_kw"]).reset_index(drop=True)
    split_ts = f_recent["timestamp_start"].quantile(0.85)
    f_tr = f_recent[f_recent["timestamp_start"] < split_ts]
    f_te = f_recent[f_recent["timestamp_start"] >= split_ts]
    flat_model = XGBRegressor(
        n_estimators=140, learning_rate=0.07, max_depth=5, random_state=42, n_jobs=1
    ).fit(f_tr[flat_feat_cols], f_tr["avg_power_kw"], verbose=False)
    f_preds = np.maximum(0.0, flat_model.predict(f_te[flat_feat_cols]))
    flat_eval = compute_regression_metrics(
        f_te["avg_power_kw"].to_numpy(dtype=np.float64),
        f_preds.astype(np.float64),
    )
    joblib.dump(
        {"model": flat_model, "feature_cols": flat_feat_cols}, m_dir / "flat_shared_model.joblib"
    )

    # 4. Save complete evaluation summary (with explicit synthetic disclaimer)
    eval_summary = {
        "provenance": "synthetic_demo_society_evaluation",
        "disclaimer": (
            "All metrics evaluate synthetic GreenView Residency simulation data and must NOT "
            "be compared directly against real historical meter accuracy."
        ),
        "selected_model": best_name,
        "dataset_splits": {
            "total_hours": int(n),
            "train_rows": int(len(train_df)),
            "validation_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
            "train_range": (
                f"{train_df['timestamp_start'].min()} to {train_df['timestamp_start'].max()}"
            ),
            "val_range": f"{val_df['timestamp_start'].min()} to {val_df['timestamp_start'].max()}",
            "test_range": (
                f"{test_df['timestamp_start'].min()} to {test_df['timestamp_start'].max()}"
            ),
        },
        "society_test_metrics": test_metrics,
        "society_baseline_24h_test_metrics": naive_test_metrics,
        "building_test_metrics": bld_eval,
        "flat_shared_test_metrics": flat_eval,
    }
    report_path = r_dir / "evaluation_summary.json"
    report_path.write_text(json.dumps(eval_summary, indent=2), encoding="utf-8")

    return SocietyMLResult(
        selected_model=best_name,
        test_wape_pct=float(test_metrics["wape_pct"]),
        test_rmse_kw=float(test_metrics["rmse_kw"]),
        test_r2=float(test_metrics["r2_score"]),
        building_wape_pct={k: float(v["wape_pct"]) for k, v in bld_eval.items()},
        flat_shared_wape_pct=float(flat_eval["wape_pct"]),
        model_path=soc_model_path,
        report_path=report_path,
    )
