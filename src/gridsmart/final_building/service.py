"""Service layer for GreenView Residency Final 200-Flat Single-Building Application."""

from __future__ import annotations

import io
import json
import os
import time
from datetime import UTC, datetime
from typing import Any

import joblib
import numpy as np
import pandas as pd

from gridsmart.final_building.config import FinalBuildingSettings, load_final_building_settings
from gridsmart.final_building.email_service import (
    _submit_smtp_email,
    compose_flat_owner_email,
    compose_recommendation_email,
    get_allowed_recipients,
    send_notifications_to_all,
    send_recommendation_email,
)
from gridsmart.final_building.milp_optimizer import run_final_building_milp
from gridsmart.final_building.pdf_reports import (
    build_demand_forecast_pdf,
    build_flexible_device_pdf,
)
from gridsmart.final_building.resident_auth import ResidentAuthStore


class FinalBuildingService:
    """Self-contained service for 1 building (20 floors x 10 flats = 200 flats)."""

    def __init__(self, cfg: FinalBuildingSettings | None = None) -> None:
        self.cfg = cfg or load_final_building_settings()
        self._cache: dict[str, Any] = {}
        self._bld_future_cache: dict[str, Any] | None = None
        self._flat_future_cache: dict[str, dict[str, Any]] = {}
        self._multi_horizon_cache: list[dict[str, Any]] | None = None
        self._last_opt: dict[str, Any] | None = None
        self._auth_store: ResidentAuthStore | None = None
        self._realtime_mgr: Any | None = None

    @property
    def realtime(self) -> Any:
        if self._realtime_mgr is None:
            from gridsmart.final_building.realtime_monitor import RealtimeMonitoringManager

            self._realtime_mgr = RealtimeMonitoringManager(self)
        return self._realtime_mgr

    @property
    def auth_store(self) -> ResidentAuthStore:
        if self._auth_store is None:
            self._auth_store = ResidentAuthStore(
                self.cfg.paths.metadata_dir,
                flats_df=self._df("flats", "flats_master.parquet"),
            )
        return self._auth_store

    def _load_profile_overrides(self) -> dict[str, dict[str, Any]]:
        path = self.cfg.paths.metadata_dir / "resident_profile_overrides.json"
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def update_resident_profile(
        self,
        flat_id: str,
        *,
        resident_name: str,
        resident_phone_number: str,
        resident_email_id: str,
        occupants: int,
    ) -> dict[str, Any]:
        overrides = self._load_profile_overrides()
        clean_name = resident_name.strip()
        clean_phone = resident_phone_number.strip()
        clean_email = resident_email_id.strip()
        clean_occ = max(1, min(20, int(occupants)))
        if not clean_name:
            raise ValueError("Resident name cannot be empty.")
        if not clean_email or "@" not in clean_email:
            raise ValueError("Please provide a valid email address.")
        overrides[flat_id] = {
            "resident_name": clean_name,
            "resident_phone_number": clean_phone,
            "resident_email_id": clean_email,
            "occupants": clean_occ,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        self.cfg.paths.metadata_dir.mkdir(parents=True, exist_ok=True)
        path = self.cfg.paths.metadata_dir / "resident_profile_overrides.json"
        path.write_text(json.dumps(overrides, indent=2), encoding="utf-8")
        self.auth_store.update_account_contact(flat_id, clean_name, clean_email)
        return overrides[flat_id]

    def _load_appliance_overrides(self) -> dict[str, list[dict[str, Any]]]:
        path = self.cfg.paths.metadata_dir / "resident_appliance_overrides.json"
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def update_resident_appliances(
        self, flat_id: str, appliances: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        for item in appliances:
            did = str(item.get("device_id", "")).strip()
            if not did:
                continue
            qty = max(1, min(20, int(item.get("quantity", 1))))
            rated = max(0.01, min(25.0, float(item.get("rated_power_kw", 0.5))))
            hrs = max(0.5, min(24.0, float(item.get("typical_operating_hours", 1.0))))
            is_flex = bool(item.get("is_flexible", False))
            cleaned.append(
                {
                    "device_id": did,
                    "quantity": qty,
                    "rated_power_kw": round(rated, 2),
                    "typical_operating_hours": round(hrs, 1),
                    "is_flexible": is_flex,
                }
            )
        overrides = self._load_appliance_overrides()
        overrides[flat_id] = cleaned
        self.cfg.paths.metadata_dir.mkdir(parents=True, exist_ok=True)
        path = self.cfg.paths.metadata_dir / "resident_appliance_overrides.json"
        path.write_text(json.dumps(overrides, indent=2), encoding="utf-8")
        if self._realtime_mgr is not None:
            self._realtime_mgr.refresh_flat_appliances(flat_id, cleaned)
        return cleaned

    def _load_opt_history(self) -> list[dict[str, Any]]:
        path = self.cfg.paths.metadata_dir / "optimization_history.json"
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_opt_run(self, res: dict[str, Any]) -> None:
        self.cfg.paths.metadata_dir.mkdir(parents=True, exist_ok=True)
        history = self._load_opt_history()
        shifted_recs = [r for r in res.get("device_recommendations", []) if r.get("was_shifted")]
        entry = {
            "optimization_id": res["optimization_id"],
            "forecast_date": res["forecast_date"],
            "created_at": datetime.now(UTC).isoformat(),
            "original_peak_kw": res["original_peak_kw"],
            "optimized_peak_kw": res["optimized_peak_kw"],
            "peak_reduction_kw": res["peak_reduction_kw"],
            "peak_reduction_pct": res["peak_reduction_pct"],
            "appliances_rescheduled": res["appliances_rescheduled"],
            "device_recommendations": shifted_recs,
        }
        history.append(entry)
        history = history[-20:]
        path = self.cfg.paths.metadata_dir / "optimization_history.json"
        tmp = self.cfg.paths.metadata_dir / f".optimization_history_{os.getpid()}.tmp"
        payload = json.dumps(history, indent=2)
        for attempt in range(4):
            try:
                tmp.write_text(payload, encoding="utf-8")
                os.replace(tmp, path)
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(0.05)

    def _get_persisted_opt_for_date(self, forecast_date: str) -> dict[str, Any] | None:
        for entry in reversed(self._load_opt_history()):
            if entry.get("forecast_date") == forecast_date:
                return entry
        return None

    def _bundle(self, fname: str) -> dict[str, Any] | None:
        key = f"model::{fname}"
        if key not in self._cache:
            path = self.cfg.paths.models_dir / fname
            self._cache[key] = joblib.load(path) if path.exists() else None
        return self._cache[key]

    @staticmethod
    def _validate_forecast_date(forecast_date: str) -> pd.Timestamp:
        try:
            ts = pd.Timestamp(f"{forecast_date} 00:00:00")
        except Exception as exc:
            raise ValueError(f"Invalid forecast_date '{forecast_date}'. Use YYYY-MM-DD.") from exc
        if pd.isna(ts) or len(forecast_date.strip()) != 10:
            raise ValueError(f"Invalid forecast_date '{forecast_date}'. Use YYYY-MM-DD.")
        if ts < pd.Timestamp("2024-01-08 00:00:00") or ts > pd.Timestamp("2028-12-31 00:00:00"):
            raise ValueError(
                f"Forecast date '{forecast_date}' must be between 2024-01-08 and 2028-12-31."
            )
        return ts

    @staticmethod
    def _fast_predict_one(model: Any, x_f32: np.ndarray) -> float:
        if hasattr(model, "estimators_") and model.estimators_:
            return float(np.mean([est.tree_.predict(x_f32)[0, 0] for est in model.estimators_]))
        if hasattr(model, "get_booster"):
            return float(model.get_booster().inplace_predict(x_f32)[0])
        return float(model.predict(x_f32)[0])

    @staticmethod
    def _build_building_feature_vec(
        hist_vals: list[float], t_cur: pd.Timestamp, feat_cols: list[str]
    ) -> np.ndarray:
        row_map = {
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
        return np.array([[row_map[c] for c in feat_cols]], dtype=np.float32)

    def _horizon_metadata(self, days_beyond: int) -> tuple[str, str]:
        if days_beyond <= 0:
            return (
                "historical",
                "Historical Evaluation Mode: Comparing causal 24h predictions against "
                "recorded observations.",
            )
        if days_beyond <= 7:
            return (
                "short_term",
                f"Short-term future forecast ({days_beyond} day(s) beyond 2026-05-31). "
                "Uses recursive lag updates; uncertainty increases with distance.",
            )
        if days_beyond <= 30:
            return (
                "medium_term",
                f"Medium-term future forecast ({days_beyond} days beyond 2026-05-31). "
                "Multi-step recursive predictions accumulate greater uncertainty over "
                "longer horizons.",
            )
        return (
            "long_term",
            f"Long-term future forecast ({days_beyond} days beyond 2026-05-31). "
            "Distant multi-month predictions carry substantially higher uncertainty than "
            "1-day forecasts.",
        )

    def _get_multi_horizon_eval(self) -> list[dict[str, Any]]:
        if self._multi_horizon_cache is not None:
            return self._multi_horizon_cache
        bundle = self._bundle("building_model.joblib")
        if bundle is None:
            self._multi_horizon_cache = []
            return []
        hbld = (
            self._df("hbld", "hourly_building_consumption.parquet")
            .sort_values("timestamp_start")
            .reset_index(drop=True)
        )
        ts_series = pd.to_datetime(hbld["timestamp_start"])
        eval_path = self.cfg.paths.reports_dir / "evaluation_summary.json"
        test_start_str = "2026-01-20 18:00:00"
        if eval_path.exists():
            es = json.loads(eval_path.read_text(encoding="utf-8"))
            test_start_str = str(
                es.get("dataset_splits", {}).get("test_range", test_start_str)
            ).split(" to ")[0]
        test_start = pd.Timestamp(test_start_str)
        mask = ts_series >= test_start
        if not mask.any():
            self._multi_horizon_cache = []
            return []
        idx0 = max(168, int(hbld.index[mask][0]))
        vals_all = hbld["total_power_kw"].astype(float).tolist()
        ts_all = ts_series.tolist()
        model = bundle["model"]
        feat_cols = bundle["feature_cols"]
        results: list[dict[str, Any]] = []
        for days in (1, 7, 30):
            hrs = days * 24
            yt_l: list[float] = []
            yp_l: list[float] = []
            for st in range(idx0, len(vals_all) - hrs + 1, hrs):
                hv = vals_all[:st].copy()
                for h in range(hrs):
                    tc = ts_all[st + h]
                    xf = self._build_building_feature_vec(hv, tc, feat_cols)
                    p = max(10.0, self._fast_predict_one(model, xf))
                    hv.append(p)
                    yt_l.append(vals_all[st + h])
                    yp_l.append(p)
            if not yt_l:
                continue
            yt = np.array(yt_l, dtype=np.float64)
            yp = np.array(yp_l, dtype=np.float64)
            ss_tot = float(np.sum((yt - np.mean(yt)) ** 2))
            results.append(
                {
                    "horizon_days": days,
                    "windows": len(yt_l) // hrs,
                    "mae_kw": round(float(np.mean(np.abs(yp - yt))), 2),
                    "rmse_kw": round(float(np.sqrt(np.mean((yp - yt) ** 2))), 2),
                    "wape_pct": round(
                        float(np.sum(np.abs(yp - yt)) / max(1e-6, np.sum(np.abs(yt))) * 100.0), 2
                    ),
                    "r2_score": (
                        round(float(1.0 - np.sum((yt - yp) ** 2) / ss_tot), 4)
                        if ss_tot > 1e-6
                        else None
                    ),
                }
            )
        self._multi_horizon_cache = results
        return results

    def _df(self, key: str, fname: str) -> pd.DataFrame:
        if key not in self._cache:
            path = self.cfg.paths.processed_dir / fname
            if not path.exists():
                raise FileNotFoundError(f"Final building dataset missing: {path}")
            self._cache[key] = pd.read_parquet(path)
        return self._cache[key]

    @staticmethod
    def _status_from_util(util_pct: float | None, meter_status: str) -> str:
        if meter_status == "offline" or util_pct is None:
            return "unavailable"
        if util_pct < 35.0:
            return "low"
        if util_pct < 70.0:
            return "normal"
        if util_pct < 95.0:
            return "high"
        return "very_high"

    def _predict_flat_day(
        self, flat_row: dict[str, Any], hflat: pd.DataFrame, target_date: str
    ) -> dict[str, Any]:
        """Forecast 24h [00:00..23:00] for one flat using causal recursive lag features."""
        fid = str(flat_row["Flat_ID"])
        bundle = self._bundle("flat_shared_model.joblib")
        flat_type_map = {"1 BHK": 1.0, "2 BHK": 2.0, "3 BHK": 3.0, "4 BHK": 4.0}

        fh = hflat[hflat["Flat_ID"] == fid].sort_values("timestamp_start").copy()
        fh["ts"] = pd.to_datetime(fh["timestamp_start"])
        origin_ts = pd.Timestamp(f"{target_date} 00:00:00")
        last_hist_ts = fh["ts"].max()
        actual_day = fh[(fh["ts"] >= origin_ts) & (fh["ts"] < origin_ts + pd.Timedelta(hours=24))]
        act_map = actual_day.set_index("ts")["avg_power_kw"].to_dict()

        preds: list[dict[str, Any]] = []
        if bundle is None:
            hist = fh[fh["ts"] < origin_ts]
            if len(hist) < 168:
                hist = fh.iloc[:168]
            hist_vals = hist["avg_power_kw"].astype(float).tolist()
            for h in range(24):
                t_cur = origin_ts + pd.Timedelta(hours=h)
                p = hist_vals[-24] if len(hist_vals) >= 24 else 0.5
                hist_vals.append(float(p))
                act = act_map.get(t_cur)
                preds.append(
                    {
                        "timestamp": t_cur.strftime("%Y-%m-%d %H:%M:%S"),
                        "hour": t_cur.strftime("%H:%M"),
                        "predicted_kw": round(float(p), 3),
                        "actual_kw": round(float(act), 3) if act is not None else None,
                    }
                )
        else:
            model = bundle["model"]
            feat_cols = bundle["feature_cols"]
            ftype_code = flat_type_map.get(str(flat_row["Flat_Type"]), 2.0)

            def _flat_feat_vec(hv: list[float], t_cur: pd.Timestamp) -> np.ndarray:
                row_map = {
                    "lag_1h": hv[-1],
                    "lag_24h": hv[-24] if len(hv) >= 24 else hv[-1],
                    "lag_168h": hv[-168] if len(hv) >= 168 else hv[-1],
                    "roll_mean_24h": float(np.mean(hv[-24:])),
                    "House_Area_sqft": float(flat_row["House_Area_sqft"]),
                    "Number_of_Occupants": float(flat_row["Number_of_Occupants"]),
                    "Total_Registered_Appliances": float(flat_row["Total_Registered_Appliances"]),
                    "Total_Connected_Load_kW": float(flat_row["Total_Connected_Load_kW"]),
                    "Sanctioned_Load_kW": float(flat_row["Sanctioned_Load_kW"]),
                    "flat_type_code": ftype_code,
                    "hour_sin": float(np.sin(2 * np.pi * t_cur.hour / 24.0)),
                    "hour_cos": float(np.cos(2 * np.pi * t_cur.hour / 24.0)),
                    "dow_sin": float(np.sin(2 * np.pi * t_cur.dayofweek / 7.0)),
                    "dow_cos": float(np.cos(2 * np.pi * t_cur.dayofweek / 7.0)),
                    "is_weekend": float(1.0 if t_cur.dayofweek >= 5 else 0.0),
                }
                return np.array([[row_map[c] for c in feat_cols]], dtype=np.float32)

            if origin_ts > last_hist_ts:
                fcache = self._flat_future_cache.get(fid)
                if fcache is None:
                    fcache = {
                        "vals": fh["avg_power_kw"].astype(float).tolist(),
                        "last_ts": last_hist_ts,
                        "map": {},
                    }
                    self._flat_future_cache[fid] = fcache
                target_end_ts = origin_ts + pd.Timedelta(hours=23)
                while fcache["last_ts"] < target_end_ts:
                    t_next = fcache["last_ts"] + pd.Timedelta(hours=1)
                    xf = _flat_feat_vec(fcache["vals"], t_next)
                    pred_kw = max(0.05, self._fast_predict_one(model, xf))
                    fcache["vals"].append(pred_kw)
                    fcache["map"][t_next] = pred_kw
                    fcache["last_ts"] = t_next
                for h in range(24):
                    t_cur = origin_ts + pd.Timedelta(hours=h)
                    pred_kw = fcache["map"][t_cur]
                    preds.append(
                        {
                            "timestamp": t_cur.strftime("%Y-%m-%d %H:%M:%S"),
                            "hour": t_cur.strftime("%H:%M"),
                            "predicted_kw": round(pred_kw, 3),
                            "actual_kw": None,
                        }
                    )
            else:
                hist = fh[fh["ts"] < origin_ts]
                if len(hist) < 168:
                    hist = fh.iloc[:168]
                hist_vals = hist["avg_power_kw"].astype(float).tolist()
                for h in range(24):
                    t_cur = origin_ts + pd.Timedelta(hours=h)
                    xf = _flat_feat_vec(hist_vals, t_cur)
                    pred_kw = max(0.05, self._fast_predict_one(model, xf))
                    hist_vals.append(pred_kw)
                    act = act_map.get(t_cur)
                    preds.append(
                        {
                            "timestamp": t_cur.strftime("%Y-%m-%d %H:%M:%S"),
                            "hour": t_cur.strftime("%H:%M"),
                            "predicted_kw": round(pred_kw, 3),
                            "actual_kw": round(float(act), 3) if act is not None else None,
                        }
                    )

        pred_vals = [p["predicted_kw"] for p in preds]
        act_vals = [p["actual_kw"] for p in preds if p["actual_kw"] is not None]
        pk_pred_idx = int(np.argmax(pred_vals))
        pk_act_idx = int(np.argmax(act_vals)) if len(act_vals) == 24 else None

        eval_mae = eval_rmse = eval_mape = eval_wape = eval_r2 = None
        if len(act_vals) == 24:
            yt = np.array(act_vals, dtype=np.float64)
            yp = np.array(pred_vals, dtype=np.float64)
            eval_mae = round(float(np.mean(np.abs(yp - yt))), 3)
            eval_rmse = round(float(np.sqrt(np.mean((yp - yt) ** 2))), 3)
            nz = np.abs(yt) > 1e-6
            eval_mape = (
                round(float(np.mean(np.abs((yp[nz] - yt[nz]) / yt[nz])) * 100.0), 2)
                if np.any(nz)
                else None
            )
            eval_wape = round(
                float(np.sum(np.abs(yp - yt)) / max(1e-6, np.sum(np.abs(yt))) * 100.0), 2
            )
            ss_tot = float(np.sum((yt - np.mean(yt)) ** 2))
            eval_r2 = (
                round(float(1.0 - np.sum((yt - yp) ** 2) / ss_tot), 4) if ss_tot > 1e-6 else None
            )

        return {
            "predictions": preds,
            "has_actuals": len(act_vals) == 24,
            "predicted_peak_kw": round(max(pred_vals), 3),
            "predicted_peak_hour": preds[pk_pred_idx]["hour"],
            "actual_peak_kw": round(max(act_vals), 3) if pk_act_idx is not None else None,
            "actual_peak_hour": preds[pk_act_idx]["hour"] if pk_act_idx is not None else None,
            "peak_magnitude_diff_kw": (
                round(max(pred_vals) - max(act_vals), 3) if pk_act_idx is not None else None
            ),
            "peak_timing_diff_hours": (
                abs(pk_pred_idx - pk_act_idx) if pk_act_idx is not None else None
            ),
            "mae_kw": eval_mae,
            "rmse_kw": eval_rmse,
            "mape_pct": eval_mape,
            "wape_pct": eval_wape,
            "r2_score": eval_r2,
        }

    def get_building_grid(
        self,
        *,
        selected_date: str = "2026-05-15",
        hour: int = 19,
        mode: str = "actual",
        floor: int | None = None,
        status_filter: str | None = None,
        schedule_change_only: bool = False,
        high_demand_only: bool = False,
        search: str | None = None,
    ) -> dict[str, Any]:
        flats = self._df("flats", "flats_master.parquet").copy()
        apps = self._df("apps", "appliances_master.parquet")
        hflat = self._df("hflat", "hourly_flat_consumption.parquet")
        hbld = self._df("hbld", "hourly_building_consumption.parquet")
        reqs = self._df("reqs", "flexible_requests.parquet")

        ts_target = pd.Timestamp(f"{selected_date} {hour:02d}:00:00")
        hflat_ts = pd.to_datetime(hflat["timestamp_start"])
        hour_slice = hflat[hflat_ts == ts_target]
        if hour_slice.empty:
            # Nearest previous day same hour when viewing future date (e.g. 2026-06-01)
            latest_ts = hflat_ts.max().floor("D") + pd.Timedelta(hours=hour)
            hour_slice = hflat[hflat_ts == latest_ts]
            actuals_available = False
        else:
            actuals_available = True

        act_map = hour_slice.set_index("Flat_ID")["avg_power_kw"].to_dict()

        # Predicted flat demand for this hour (fast per-flat typical lag-based estimate)
        prev_day_slice = hflat[hflat_ts == (ts_target - pd.Timedelta(days=1))]
        prev_map = prev_day_slice.set_index("Flat_ID")["avg_power_kw"].to_dict()

        # Scheduled flexible kW at selected hour before & after MILP
        orig_sched_map: dict[str, float] = {}
        opt_sched_map: dict[str, float] = {}
        active_apps_before: dict[str, int] = {}
        active_apps_after: dict[str, int] = {}

        if not self._last_opt or self._last_opt["forecast_date"] != selected_date:
            self.optimize_building(forecast_date=selected_date)

        shifted_flat_ids: set[str] = set()
        if self._last_opt and self._last_opt["forecast_date"] == selected_date:
            for r in self._last_opt["device_recommendations"]:
                fid = r["flat_id"]
                if r.get("was_shifted"):
                    shifted_flat_ids.add(fid)
                if hour in r["original_slots"]:
                    orig_sched_map[fid] = orig_sched_map.get(fid, 0.0) + float(r["power_kw"])
                    active_apps_before[fid] = active_apps_before.get(fid, 0) + 1
                if hour in r["recommended_slots"]:
                    opt_sched_map[fid] = opt_sched_map.get(fid, 0.0) + float(r["power_kw"])
                    active_apps_after[fid] = active_apps_after.get(fid, 0) + 1
        else:
            day_r = reqs[reqs["Request_Date"].astype(str) == selected_date]
            base_d = pd.Timestamp(f"{selected_date} 00:00:00")
            for r in day_r.to_dict(orient="records"):
                s0 = int(
                    (pd.Timestamp(r["Original_Start_Timestamp"]) - base_d).total_seconds() // 3600
                )
                s1 = s0 + max(1, int(round(float(r["Required_Operating_Duration_Hours"]))))
                if s0 <= hour < s1:
                    fid = str(r["Flat_ID"])
                    pw = float(r["Required_Energy_kWh"]) / max(1, s1 - s0)
                    orig_sched_map[fid] = orig_sched_map.get(fid, 0.0) + pw
                    opt_sched_map[fid] = opt_sched_map.get(fid, 0.0) + pw
                    active_apps_before[fid] = active_apps_before.get(fid, 0) + 1
                    active_apps_after[fid] = active_apps_after.get(fid, 0) + 1

        # Count always-on base appliances + scheduled flexible ones
        base_apps_cnt = apps[~apps["Is_Flexible"]].groupby("Flat_ID")["Device_ID"].count().to_dict()

        # Building summary at selected date/hour
        hbld_ts = pd.to_datetime(hbld["timestamp_start"])
        b_day = hbld[hbld_ts.dt.strftime("%Y-%m-%d") == selected_date]
        b_peak_kw = round(float(b_day["total_power_kw"].max()), 2) if not b_day.empty else None
        b_hour = hbld[hbld_ts == ts_target]
        b_hour_kw = round(float(b_hour["total_power_kw"].iloc[0]), 2) if not b_hour.empty else None

        cells: list[dict[str, Any]] = []
        status_counts = {"low": 0, "normal": 0, "high": 0, "very_high": 0, "unavailable": 0}

        for row in flats.sort_values(
            ["Floor_Number", "Flat_Number"], ascending=[False, True]
        ).to_dict(orient="records"):
            fid = str(row["Flat_ID"])
            fnum = str(row["Flat_Number"])
            fl_no = int(row["Floor_Number"])
            max_kw = float(row["Maximum_Allowed_Load_kW"])
            act_kw = float(act_map[fid]) if (actuals_available and fid in act_map) else None
            pred_kw = round(
                float(prev_map.get(fid, act_kw if act_kw is not None else 1.2)),
                3,
            )
            orig_flx = round(float(orig_sched_map.get(fid, 0.0)), 3)
            opt_flx = round(float(opt_sched_map.get(fid, 0.0)), 3)
            bg_est = max(0.2, (act_kw if act_kw is not None else pred_kw) - orig_flx)
            orig_sched_tot = round(bg_est + orig_flx, 3)
            opt_sched_tot = round(bg_est + opt_flx, 3)

            if mode == "predicted":
                disp_kw: float | None = pred_kw
            elif mode == "original_scheduled":
                disp_kw = orig_sched_tot
            elif mode == "optimized_scheduled":
                disp_kw = opt_sched_tot
            else:
                disp_kw = act_kw

            util_pct = (disp_kw / max_kw * 100.0) if (disp_kw is not None and max_kw > 0) else None
            st_color = self._status_from_util(util_pct, str(row["Meter_Status"]))
            status_counts[st_color] += 1
            needs_change = fid in shifted_flat_ids

            # Visibility filters
            visible = True
            if floor is not None and fl_no != floor:
                visible = False
            if status_filter and status_filter != "ALL" and st_color != status_filter:
                visible = False
            if schedule_change_only and not needs_change:
                visible = False
            if high_demand_only and st_color not in ("high", "very_high"):
                visible = False
            if search:
                q = search.strip().lower()
                if q not in fnum.lower() and q not in str(row["Resident_Name"]).lower():
                    visible = False

            cells.append(
                {
                    "flat_id": fid,
                    "flat_number": fnum,
                    "floor_number": fl_no,
                    "flat_type": str(row["Flat_Type"]),
                    "house_area_sqft": int(row["House_Area_sqft"]),
                    "resident_name": str(row["Resident_Name"]),
                    "occupants": int(row["Number_of_Occupants"]),
                    "sanctioned_load_kw": float(row["Sanctioned_Load_kW"]),
                    "maximum_allowed_load_kw": max_kw,
                    "schedule_change_required": needs_change,
                    "meter_status": str(row["Meter_Status"]),
                    "actual_kw": round(act_kw, 3) if act_kw is not None else None,
                    "predicted_kw": pred_kw,
                    "original_scheduled_kw": orig_sched_tot,
                    "optimized_scheduled_kw": opt_sched_tot,
                    "display_kw": round(disp_kw, 3) if disp_kw is not None else None,
                    "capacity_utilization_pct": round(util_pct, 1)
                    if util_pct is not None
                    else None,
                    "active_appliances": int(base_apps_cnt.get(fid, 4))
                    + (
                        active_apps_after.get(fid, 0)
                        if mode == "optimized_scheduled"
                        else active_apps_before.get(fid, 0)
                    ),
                    "status_color": st_color,
                    "matches_filter": visible,
                }
            )

        return {
            "building_name": self.cfg.building.building_name,
            "floors": self.cfg.building.floors,
            "flats_per_floor": self.cfg.building.flats_per_floor,
            "total_flats": len(cells),
            "configured_grid_capacity_kw": self.cfg.building.configured_grid_capacity_kw,
            "selected_date": selected_date,
            "hour": hour,
            "mode": mode,
            "actuals_available": actuals_available,
            "building_hour_kw": b_hour_kw,
            "building_day_peak_kw": b_peak_kw,
            "status_counts": status_counts,
            "schedule_change_flats_count": len(shifted_flat_ids),
            "total_appliances": int(len(apps)),
            "is_synthetic": True,
            "cells": cells,
        }

    def list_flats(
        self,
        *,
        search: str | None = None,
        floor: int | None = None,
        schedule_change_only: bool = False,
    ) -> dict[str, Any]:
        grid = self.get_building_grid(
            search=search, floor=floor, schedule_change_only=schedule_change_only
        )
        return {"total": len(grid["cells"]), "flats": grid["cells"]}

    def get_flat_profile(
        self, flat_id_or_num: str, selected_date: str = "2026-05-15", hour: int = 19
    ) -> dict[str, Any]:
        flats = self._df("flats", "flats_master.parquet")
        apps = self._df("apps", "appliances_master.parquet")
        ops = self._df("ops", "appliance_consumption.parquet")
        hflat = self._df("hflat", "hourly_flat_consumption.parquet")

        m = flats[(flats["Flat_ID"] == flat_id_or_num) | (flats["Flat_Number"] == flat_id_or_num)]
        if m.empty:
            raise KeyError(f"Flat not found: {flat_id_or_num}")
        f_row = m.iloc[0].to_dict()
        fid = str(f_row["Flat_ID"])
        override = self._load_profile_overrides().get(fid, {})
        if override:
            f_row["Resident_Name"] = override.get("resident_name", f_row["Resident_Name"])
            f_row["Resident_Phone_Number"] = override.get(
                "resident_phone_number", f_row["Resident_Phone_Number"]
            )
            f_row["Resident_Email_ID"] = override.get(
                "resident_email_id", f_row["Resident_Email_ID"]
            )
            f_row["Number_of_Occupants"] = override.get(
                "occupants", f_row["Number_of_Occupants"]
            )
        area_sqft = int(f_row["House_Area_sqft"])

        fh = hflat[hflat["Flat_ID"] == fid].sort_values("timestamp_start").copy()
        fh["ts"] = pd.to_datetime(fh["timestamp_start"])
        ref_end = min(fh["ts"].max(), pd.Timestamp(f"{selected_date} 23:00:00"))
        sel_hour_row = fh[fh["ts"] == pd.Timestamp(f"{selected_date} {hour:02d}:00:00")]
        selected_hour_kw = (
            round(float(sel_hour_row["avg_power_kw"].iloc[0]), 3)
            if not sel_hour_row.empty
            else None
        )

        daily_slice = fh[(fh["ts"] > ref_end - pd.Timedelta(hours=24)) & (fh["ts"] <= ref_end)]
        weekly_slice = fh[(fh["ts"] > ref_end - pd.Timedelta(days=7)) & (fh["ts"] <= ref_end)]
        monthly_slice = fh[(fh["ts"] > ref_end - pd.Timedelta(days=30)) & (fh["ts"] <= ref_end)]
        prev_daily = fh[
            (fh["ts"] > ref_end - pd.Timedelta(hours=48))
            & (fh["ts"] <= ref_end - pd.Timedelta(hours=24))
        ]

        daily_kwh = round(float(daily_slice["energy_kwh"].sum()), 2)
        weekly_kwh = round(float(weekly_slice["energy_kwh"].sum()), 2)
        monthly_kwh = round(float(monthly_slice["energy_kwh"].sum()), 2)
        prev_day_kwh = round(float(prev_daily["energy_kwh"].sum()), 2)

        # Peer normalized comparisons (similar size +-15% and same flat_type)
        similar_size_ids = set(
            flats[
                (flats["House_Area_sqft"] >= area_sqft * 0.85)
                & (flats["House_Area_sqft"] <= area_sqft * 1.15)
            ]["Flat_ID"]
        )
        same_type_ids = set(flats[flats["Flat_Type"] == f_row["Flat_Type"]]["Flat_ID"])
        day_all = hflat[
            (pd.to_datetime(hflat["timestamp_start"]) > ref_end - pd.Timedelta(hours=24))
            & (pd.to_datetime(hflat["timestamp_start"]) <= ref_end)
        ]
        sim_size_avg = round(
            float(
                day_all[day_all["Flat_ID"].isin(similar_size_ids)]
                .groupby("Flat_ID")["energy_kwh"]
                .sum()
                .mean()
            ),
            2,
        )
        same_type_avg = round(
            float(
                day_all[day_all["Flat_ID"].isin(same_type_ids)]
                .groupby("Flat_ID")["energy_kwh"]
                .sum()
                .mean()
            ),
            2,
        )

        # Forecast 24h for this flat
        fc = self._predict_flat_day(f_row, hflat, selected_date)

        # Per-flat held-out test metrics from Model Performance
        per_flat_path = self.cfg.paths.reports_dir / "per_flat_evaluation.parquet"
        heldout_metrics = None
        if per_flat_path.exists():
            pf = pd.read_parquet(per_flat_path)
            pm = pf[pf["flat_id"] == fid]
            if not pm.empty:
                heldout_metrics = pm.iloc[0].to_dict()

        # Appliances & simulated consumption breakdown
        f_apps = apps[apps["Flat_ID"] == fid].sort_values(
            ["Is_Flexible", "Device_Priority"], ascending=[False, True]
        )
        app_ovr_map = {
            str(x["device_id"]): x for x in self._load_appliance_overrides().get(fid, [])
        }
        f_ops = ops[(ops["Flat_ID"] == fid) & (ops["Date"].astype(str) == selected_date)]
        ops_energy_map = f_ops.groupby("Appliance_Name")["Energy_Consumed_kWh"].sum().to_dict()

        app_list = []
        breakdown = []
        for a in f_apps.to_dict(orient="records"):
            did = str(a["Device_ID"])
            nm = str(a["Appliance_Name"])
            ovr = app_ovr_map.get(did, {})
            qty = int(ovr.get("quantity", a["Quantity"]))
            rated_kw = float(ovr.get("rated_power_kw", a["Rated_Power_kW"]))
            typ_hrs = float(ovr.get("typical_operating_hours", a["Typical_Daily_Operating_Hours"]))
            is_flex = bool(ovr.get("is_flexible", a["Is_Flexible"]))
            sim_kwh = (
                round(rated_kw * typ_hrs, 2)
                if ovr
                else float(ops_energy_map.get(nm, a["Typical_Daily_Energy_kWh"]))
            )
            is_active = bool(
                not is_flex and (hour >= 6 or nm in ("Refrigerator", "Wi-Fi Router"))
            )
            if self._last_opt and self._last_opt["forecast_date"] == selected_date:
                rec_match = [
                    r
                    for r in self._last_opt["device_recommendations"]
                    if r["device_id"] == did
                ]
                if rec_match and hour in rec_match[0]["recommended_slots"]:
                    is_active = True
            app_list.append(
                {
                    "device_id": did,
                    "appliance_name": nm,
                    "category": str(a["Appliance_Category"]),
                    "quantity": qty,
                    "rated_power_kw": rated_kw,
                    "typical_operating_hours": typ_hrs,
                    "simulated_daily_kwh": round(sim_kwh, 2),
                    "is_flexible": is_flex,
                    "is_interruptible": bool(a["Is_Interruptible"]),
                    "active_at_selected_hour": is_active,
                    "allowed_window": (
                        f"{a['Earliest_Operating_Time']}–{a['Latest_Completion_Time']}"
                    ),
                    "eligibility_status": (
                        "Flexible (Eligible)" if is_flex else "Protected Essential"
                    ),
                }
            )
            breakdown.append({"appliance_name": nm, "simulated_kwh": round(sim_kwh, 2)})

        tot_sim = max(1e-6, sum(b["simulated_kwh"] for b in breakdown))
        for b in breakdown:
            b["share_pct"] = round(b["simulated_kwh"] / tot_sim * 100.0, 1)
        breakdown.sort(key=lambda x: x["simulated_kwh"], reverse=True)

        # Optimization recs (ONLY rescheduled appliances) & flat before/after demand curve
        opt_source: dict[str, Any] | None = None
        if self._last_opt and self._last_opt["forecast_date"] == selected_date:
            opt_source = self._last_opt
        else:
            opt_source = self._get_persisted_opt_for_date(selected_date)
        if not opt_source:
            opt_source = self.optimize_building(forecast_date=selected_date)

        opt_recs: list[dict[str, Any]] = [
            r
            for r in opt_source.get("device_recommendations", [])
            if r["flat_id"] == fid and r.get("was_shifted")
        ]
        before_after: list[dict[str, Any]] = []
        if opt_recs:
            for h_i in range(24):
                base_p = (
                    fc["predictions"][h_i]["actual_kw"] or fc["predictions"][h_i]["predicted_kw"]
                )
                delta = 0.0
                for rec in opt_recs:
                    if h_i in rec["original_slots"]:
                        delta -= float(rec["power_kw"])
                    if h_i in rec["recommended_slots"]:
                        delta += float(rec["power_kw"])
                before_after.append(
                    {
                        "hour": f"{h_i:02d}:00",
                        "before_kw": round(base_p, 3),
                        "after_kw": round(max(0.05, base_p + delta), 3),
                    }
                )

        # 30-day historical daily consumption series for this flat
        hist_daily_series: list[dict[str, Any]] = []
        if not monthly_slice.empty:
            ms_copy = monthly_slice.copy()
            ms_copy["date_str"] = ms_copy["ts"].dt.strftime("%Y-%m-%d")
            grp = (
                ms_copy.groupby("date_str", sort=True)
                .agg(daily_kwh=("energy_kwh", "sum"), peak_kw=("avg_power_kw", "max"))
                .reset_index()
            )
            hist_daily_series = [
                {
                    "date": str(r["date_str"]),
                    "daily_kwh": round(float(r["daily_kwh"]), 2),
                    "peak_kw": round(float(r["peak_kw"]), 3),
                }
                for r in grp.to_dict(orient="records")
            ]

        # Previous optimization recommendations & email notification history for this flat
        fno_str = str(f_row["Flat_Number"])
        prev_recs: list[dict[str, Any]] = []
        for run in reversed(self._load_opt_history()):
            for rec in run.get("device_recommendations", []):
                if rec.get("flat_id") == fid and rec.get("was_shifted"):
                    prev_recs.append(
                        {
                            "optimization_id": run.get("optimization_id"),
                            "forecast_date": run.get("forecast_date"),
                            "created_at": run.get("created_at"),
                            "appliance_name": rec.get("appliance_name"),
                            "original_time": rec.get("original_time"),
                            "recommended_time": rec.get("recommended_time"),
                            "required_energy_kwh": rec.get("required_energy_kwh"),
                            "constraint_status": rec.get("constraint_status"),
                        }
                    )
        notif_history = [
            log
            for log in self.get_email_logs()
            if str(log.get("flat_number", "")) == fno_str or str(log.get("flat_id", "")) == fid
        ]

        return {
            "is_synthetic": True,
            "flat": {
                "flat_id": fid,
                "flat_number": fno_str,
                "building_name": str(f_row["Building_Name"]),
                "floor_number": int(f_row["Floor_Number"]),
                "flat_type": str(f_row["Flat_Type"]),
                "house_area_sqft": area_sqft,
                "carpet_area_sqft": int(f_row["Carpet_Area_sqft"]),
                "occupants": int(f_row["Number_of_Occupants"]),
                "resident_name": str(f_row["Resident_Name"]),
                "resident_phone_number": str(f_row["Resident_Phone_Number"]),
                "resident_email_id": (
                    str(f_row["Resident_Email_ID"])
                    if pd.notna(f_row["Resident_Email_ID"])
                    else "Not provided (dummy)"
                ),
                "meter_id": str(f_row["Meter_ID"]),
                "meter_status": str(f_row["Meter_Status"]),
                "sanctioned_load_kw": float(f_row["Sanctioned_Load_kW"]),
                "maximum_allowed_load_kw": float(f_row["Maximum_Allowed_Load_kW"]),
                "total_connected_load_kw": float(f_row["Total_Connected_Load_kW"]),
            },
            "consumption_summary": {
                "selected_date": selected_date,
                "selected_hour": f"{hour:02d}:00",
                "selected_hour_kw": selected_hour_kw,
                "daily_kwh": daily_kwh,
                "weekly_kwh": weekly_kwh,
                "monthly_kwh": monthly_kwh,
                "max_recorded_hourly_kw": round(float(fh["avg_power_kw"].max()), 3),
                "avg_hourly_kw": round(float(fh["avg_power_kw"].mean()), 3),
                "predicted_peak_kw": fc["predicted_peak_kw"],
                "predicted_peak_hour": fc["predicted_peak_hour"],
                "daily_kwh_per_sqft": round(daily_kwh / max(1, area_sqft), 4),
            },
            "forecast_comparison": fc,
            "historical_daily_series": hist_daily_series,
            "held_out_evaluation": heldout_metrics,
            "appliances": app_list,
            "appliance_breakdown": breakdown,
            "optimization_recommendations": opt_recs,
            "previous_recommendations": prev_recs[:25],
            "notification_history": list(reversed(notif_history))[:25],
            "before_after_series": before_after,
            "peer_comparison": {
                "this_flat_daily_kwh": daily_kwh,
                "previous_day_kwh": prev_day_kwh,
                "similar_size_avg_kwh": sim_size_avg,
                "same_flat_type_avg_kwh": same_type_avg,
            },
        }

    def generate_forecast(
        self,
        *,
        scope: str = "building",
        target_id: str | None = None,
        forecast_date: str = "2026-05-15",
    ) -> dict[str, Any]:
        """Generate 24h Actual vs Predicted or cached future forecast for Building or Flat."""
        origin_ts = self._validate_forecast_date(forecast_date)
        flats = self._df("flats", "flats_master.parquet")
        hflat = self._df("hflat", "hourly_flat_consumption.parquet")
        hbld = self._df("hbld", "hourly_building_consumption.parquet")

        hbld_s = hbld.sort_values("timestamp_start").copy()
        hbld_s["ts"] = pd.to_datetime(hbld_s["timestamp_start"])
        last_hist_ts = hbld_s["ts"].max()
        last_hist_date = last_hist_ts.strftime("%Y-%m-%d")
        days_beyond = max(0, (origin_ts.normalize() - last_hist_ts.normalize()).days)
        horizon_tier, reliability_note = self._horizon_metadata(days_beyond)

        eval_summary_path = self.cfg.paths.reports_dir / "evaluation_summary.json"
        test_start_str = "2026-01-01"
        eval_summary: dict[str, Any] = {}
        if eval_summary_path.exists():
            eval_summary = json.loads(eval_summary_path.read_text(encoding="utf-8"))
            test_start_str = str(
                eval_summary.get("dataset_splits", {}).get("test_range", "2026-01-01")
            ).split(" to ")[0][:10]

        date_category = (
            "future_forecast"
            if origin_ts > last_hist_ts
            else ("held_out_test" if forecast_date >= test_start_str else "historical_training_val")
        )

        if scope == "flat" and target_id:
            m = flats[(flats["Flat_ID"] == target_id) | (flats["Flat_Number"] == target_id)]
            if m.empty:
                raise KeyError(f"Flat not found: {target_id}")
            f_row = m.iloc[0].to_dict()
            fc = self._predict_flat_day(f_row, hflat, forecast_date)
            pred_daily_kwh = round(sum(p["predicted_kw"] for p in fc["predictions"]), 2)
            return {
                "scope": "flat",
                "target_id": str(f_row["Flat_Number"]),
                "forecast_date": forecast_date,
                "date_category": date_category,
                "last_historical_date": last_hist_date,
                "days_beyond_dataset": days_beyond,
                "horizon_tier": horizon_tier,
                "reliability_note": reliability_note,
                "status_message": (
                    None
                    if fc["has_actuals"]
                    else "Actual electricity readings are not yet available for this date."
                ),
                "predicted_daily_kwh": pred_daily_kwh,
                "historical_reference_metrics": eval_summary.get("flat_aggregate_test_metrics"),
                "multi_horizon_eval": (
                    self._get_multi_horizon_eval() if not fc["has_actuals"] else None
                ),
                "is_synthetic": True,
                "disclaimer": (
                    "GreenView Residency synthetic demonstration forecast. Actuals shown only "
                    "where recorded observations exist for the exact same 24 hourly timestamps."
                ),
                **fc,
            }

        # Building-level causal 24h prediction (recursive stepping for future dates)
        actual_day = hbld_s[
            (hbld_s["ts"] >= origin_ts) & (hbld_s["ts"] < origin_ts + pd.Timedelta(hours=24))
        ]
        act_map = actual_day.set_index("ts")["total_power_kw"].to_dict()

        bundle = self._bundle("building_model.joblib")
        if bundle is None:
            raise FileNotFoundError("building_model.joblib missing")
        model = bundle["model"]
        feat_cols = bundle["feature_cols"]
        preds: list[dict[str, Any]] = []

        if origin_ts > last_hist_ts:
            if self._bld_future_cache is None:
                self._bld_future_cache = {
                    "vals": hbld_s["total_power_kw"].astype(float).tolist(),
                    "last_ts": last_hist_ts,
                    "map": {},
                }
            bcache = self._bld_future_cache
            target_end_ts = origin_ts + pd.Timedelta(hours=23)
            while bcache["last_ts"] < target_end_ts:
                t_next = bcache["last_ts"] + pd.Timedelta(hours=1)
                xf = self._build_building_feature_vec(bcache["vals"], t_next, feat_cols)
                p_kw = max(10.0, self._fast_predict_one(model, xf))
                bcache["vals"].append(p_kw)
                bcache["map"][t_next] = p_kw
                bcache["last_ts"] = t_next
            for h in range(24):
                t_cur = origin_ts + pd.Timedelta(hours=h)
                p_kw = bcache["map"][t_cur]
                preds.append(
                    {
                        "timestamp": t_cur.strftime("%Y-%m-%d %H:%M:%S"),
                        "hour": t_cur.strftime("%H:%M"),
                        "predicted_kw": round(p_kw, 2),
                        "actual_kw": None,
                    }
                )
        else:
            hist = hbld_s[hbld_s["ts"] < origin_ts]
            if len(hist) < 168:
                hist = hbld_s.iloc[:168]
            hist_vals = hist["total_power_kw"].astype(float).tolist()
            for h in range(24):
                t_cur = origin_ts + pd.Timedelta(hours=h)
                xf = self._build_building_feature_vec(hist_vals, t_cur, feat_cols)
                p_kw = max(10.0, self._fast_predict_one(model, xf))
                hist_vals.append(p_kw)
                act = act_map.get(t_cur)
                preds.append(
                    {
                        "timestamp": t_cur.strftime("%Y-%m-%d %H:%M:%S"),
                        "hour": t_cur.strftime("%H:%M"),
                        "predicted_kw": round(p_kw, 2),
                        "actual_kw": round(float(act), 2) if act is not None else None,
                    }
                )

        pred_vals = [p["predicted_kw"] for p in preds]
        act_vals = [p["actual_kw"] for p in preds if p["actual_kw"] is not None]
        pk_p = int(np.argmax(pred_vals))
        pk_a = int(np.argmax(act_vals)) if len(act_vals) == 24 else None

        mae = rmse = mape = wape = r2 = None
        if len(act_vals) == 24:
            yt = np.array(act_vals, dtype=np.float64)
            yp = np.array(pred_vals, dtype=np.float64)
            mae = round(float(np.mean(np.abs(yp - yt))), 2)
            rmse = round(float(np.sqrt(np.mean((yp - yt) ** 2))), 2)
            nz = np.abs(yt) > 1e-6
            mape = (
                round(float(np.mean(np.abs((yp[nz] - yt[nz]) / yt[nz])) * 100.0), 2)
                if np.any(nz)
                else None
            )
            wape = round(float(np.sum(np.abs(yp - yt)) / max(1e-6, np.sum(np.abs(yt))) * 100.0), 2)
            ss_tot = float(np.sum((yt - np.mean(yt)) ** 2))
            r2 = round(float(1.0 - np.sum((yt - yp) ** 2) / ss_tot), 4) if ss_tot > 1e-6 else None

        has_actuals = len(act_vals) == 24
        return {
            "scope": "building",
            "target_id": self.cfg.building.building_name,
            "forecast_date": forecast_date,
            "date_category": date_category,
            "last_historical_date": last_hist_date,
            "days_beyond_dataset": days_beyond,
            "horizon_tier": horizon_tier,
            "reliability_note": reliability_note,
            "status_message": (
                None
                if has_actuals
                else "Actual electricity readings are not yet available for this date."
            ),
            "predicted_daily_kwh": round(sum(pred_vals), 2),
            "historical_reference_metrics": eval_summary.get("building_test_metrics"),
            "multi_horizon_eval": self._get_multi_horizon_eval() if not has_actuals else None,
            "has_actuals": has_actuals,
            "is_synthetic": True,
            "disclaimer": (
                "GreenView Residency synthetic demonstration forecast. Actual and predicted lines "
                "align strictly on the same 24 hourly timestamps."
            ),
            "predictions": preds,
            "predicted_peak_kw": round(max(pred_vals), 2),
            "predicted_peak_hour": preds[pk_p]["hour"],
            "actual_peak_kw": round(max(act_vals), 2) if pk_a is not None else None,
            "actual_peak_hour": preds[pk_a]["hour"] if pk_a is not None else None,
            "peak_magnitude_diff_kw": round(max(pred_vals) - max(act_vals), 2)
            if pk_a is not None
            else None,
            "peak_timing_diff_hours": abs(pk_p - pk_a) if pk_a is not None else None,
            "mae_kw": mae,
            "rmse_kw": rmse,
            "mape_pct": mape,
            "wape_pct": wape,
            "r2_score": r2,
        }

    def get_model_performance(self, flat_id: str | None = None) -> dict[str, Any]:
        r_dir = self.cfg.paths.reports_dir
        summary = json.loads((r_dir / "evaluation_summary.json").read_text(encoding="utf-8"))
        comp = pd.read_csv(r_dir / "model_comparison.csv").to_dict(orient="records")
        hist = json.loads((r_dir / "training_history.json").read_text(encoding="utf-8"))
        preds = pd.read_csv(r_dir / "test_predictions.csv").head(72).to_dict(orient="records")
        dq = json.loads((r_dir / "data_quality_report.json").read_text(encoding="utf-8"))

        per_flat = pd.read_parquet(r_dir / "per_flat_evaluation.parquet")
        sel_flat_row = None
        if flat_id:
            m = per_flat[(per_flat["flat_id"] == flat_id) | (per_flat["flat_number"] == flat_id)]
            if not m.empty:
                sel_flat_row = m.iloc[0].to_dict()
        if sel_flat_row is None and not per_flat.empty:
            sel_flat_row = per_flat.iloc[0].to_dict()

        return {
            **summary,
            "model_comparison": comp,
            "training_history": hist,
            "sample_test_predictions": preds,
            "data_quality_summary": dq,
            "selected_flat_evaluation": sel_flat_row,
            "flat_wape_distribution": {
                "min": round(float(per_flat["wape_pct"].min()), 2),
                "median": round(float(per_flat["wape_pct"].median()), 2),
                "p90": round(float(per_flat["wape_pct"].quantile(0.90)), 2),
                "max": round(float(per_flat["wape_pct"].max()), 2),
            },
        }

    def optimize_building(
        self,
        *,
        forecast_date: str = "2026-05-15",
        allowed_floors: list[int] | None = None,
        allowed_categories: list[str] | None = None,
        flexibility_level: str = "default",
        custom_flexibility_pct: float | None = None,
    ) -> dict[str, Any]:
        fc = self.generate_forecast(scope="building", forecast_date=forecast_date)
        hourly_total = [float(p["predicted_kw"]) for p in fc["predictions"]]

        out = run_final_building_milp(
            forecast_date=forecast_date,
            hourly_total_demand_kw=hourly_total,
            requests_df=self._df("reqs", "flexible_requests.parquet"),
            flats_df=self._df("flats", "flats_master.parquet"),
            appliances_df=self._df("apps", "appliances_master.parquet"),
            allowed_floors=allowed_floors,
            allowed_categories=allowed_categories,
            flexibility_level=flexibility_level,
            custom_flexibility_pct=custom_flexibility_pct,
        )
        res = {
            "optimization_id": out.optimization_id,
            "forecast_date": out.forecast_date,
            "uses_simulated_future_schedules": bool(fc.get("days_beyond_dataset", 0) > 0),
            "forecast_days_beyond_dataset": int(fc.get("days_beyond_dataset", 0)),
            "objective": "minimize_peak_demand_p_max",
            "status": out.status,
            "solve_time_seconds": out.solve_time_seconds,
            "is_valid": out.is_valid,
            "constraint_violations": out.constraint_violations,
            "original_peak_kw": out.original_peak_kw,
            "optimized_peak_kw": out.optimized_peak_kw,
            "peak_reduction_kw": out.peak_reduction_kw,
            "peak_reduction_pct": out.peak_reduction_pct,
            "total_energy_before_kwh": out.total_energy_before_kwh,
            "total_energy_after_kwh": out.total_energy_after_kwh,
            "energy_conserved": out.energy_conserved,
            "flexibility_level": out.flexibility_level,
            "flexibility_share_pct": out.flexibility_share_pct,
            "selected_flexible_energy_kwh": out.selected_flexible_energy_kwh,
            "total_daily_energy_kwh": out.total_daily_energy_kwh,
            "flats_with_schedule_changes": out.flats_with_schedule_changes,
            "appliances_considered": out.appliances_considered,
            "appliances_rescheduled": out.appliances_rescheduled,
            "appliances_unchanged": out.appliances_unchanged,
            "hourly_timestamps": out.hourly_timestamps,
            "fixed_background_kw": out.fixed_background_kw,
            "original_flexible_kw": out.original_flexible_kw,
            "optimized_flexible_kw": out.optimized_flexible_kw,
            "original_total_kw": out.original_total_kw,
            "optimized_total_kw": out.optimized_total_kw,
            "device_recommendations": out.device_recommendations,
            "allowed_email_recipients": get_allowed_recipients(self.cfg),
            "is_synthetic": True,
        }
        self._last_opt = res
        self._save_opt_run(res)
        return res

    def preview_all_notifications(self, flat_number: str | None = None) -> dict[str, Any]:
        if not self._last_opt:
            self.optimize_building()
        opt_data = self._last_opt or {}
        shifted = [r for r in opt_data.get("device_recommendations", []) if r.get("was_shifted")]
        by_flat: dict[str, list[dict[str, Any]]] = {}
        for rec in shifted:
            by_flat.setdefault(str(rec["flat_number"]), []).append(rec)
        sorted_flats = sorted(by_flat.keys(), key=lambda x: (len(x), x))
        recipients = get_allowed_recipients(self.cfg)
        assignments = {
            em: (sorted_flats[idx % len(sorted_flats)] if sorted_flats else "N/A")
            for idx, em in enumerate(recipients)
        }
        chosen_flat = (
            flat_number
            if (flat_number and flat_number in by_flat)
            else (sorted_flats[0] if sorted_flats else "N/A")
        )
        f_date = str(opt_data.get("forecast_date", "2026-05-15"))
        subject, text_body, html_body = compose_flat_owner_email(
            flat_number=chosen_flat,
            flat_recs=by_flat.get(chosen_flat, []),
            forecast_date=f_date,
        )
        return {
            "optimization_id": opt_data.get("optimization_id", ""),
            "recipients": recipients,
            "flat_assignments": assignments,
            "shifted_flats": sorted_flats,
            "preview_flat_number": chosen_flat,
            "shifted_appliances_count": len(shifted),
            "flats_notified_count": len(sorted_flats),
            "subject": subject,
            "body": text_body,
            "html_body": html_body,
        }

    def send_all_notifications(
        self,
        *,
        flat_assignments: dict[str, str] | None = None,
        allow_duplicate: bool = False,
        is_dynamic_surge: bool = False,
    ) -> dict[str, Any]:
        if not self._last_opt:
            self.optimize_building()
        opt_data = self._last_opt or {}
        recs = opt_data.get("device_recommendations", [])
        return send_notifications_to_all(
            shifted_recs=recs,
            forecast_date=str(opt_data.get("forecast_date", "2026-05-15")),
            optimization_id=str(opt_data.get("optimization_id", "default")),
            cfg=self.cfg,
            flat_assignments=flat_assignments,
            allow_duplicate=allow_duplicate,
            is_dynamic_surge=is_dynamic_surge,
        )

    def send_flat_owner_email(
        self,
        *,
        flat_number: str,
        recipient_email: str,
        allow_duplicate: bool = False,
    ) -> dict[str, Any]:
        if not self._last_opt:
            self.optimize_building()
        opt_data = self._last_opt or {}
        f_date = str(opt_data.get("forecast_date", "2026-05-15"))
        opt_id = str(opt_data.get("optimization_id", "default"))
        flat_recs = [
            r
            for r in opt_data.get("device_recommendations", [])
            if str(r["flat_number"]) == str(flat_number) and r.get("was_shifted")
        ]
        subj, txt, htm = compose_flat_owner_email(
            flat_number=str(flat_number), flat_recs=flat_recs, forecast_date=f_date
        )
        return _submit_smtp_email(
            norm_email=recipient_email.strip().lower(),
            subject=subj,
            text_body=txt,
            html_body=htm,
            flat_label=str(flat_number),
            app_label=", ".join(str(r["appliance_name"]) for r in flat_recs) or "None",
            req_key=f"{opt_id}:{flat_number}",
            rec_time_label=f_date,
            cfg=self.cfg,
            allow_duplicate=allow_duplicate,
        )

    def export_flexible_devices_pdf(self, forecast_date: str | None = None) -> tuple[bytes, str]:
        if not self._last_opt or (
            forecast_date and self._last_opt.get("forecast_date") != forecast_date
        ):
            self.optimize_building(forecast_date=forecast_date or "2026-05-15")
        opt_data = self._last_opt or {}
        pdf_bytes = build_flexible_device_pdf(opt_data)
        fname = f"gridsmart_flexible_device_report_{opt_data.get('forecast_date', 'report')}.pdf"
        return pdf_bytes, fname

    def export_demand_forecast_pdf(
        self,
        *,
        scope: str = "building",
        target_id: str | None = None,
        forecast_date: str = "2026-05-15",
    ) -> tuple[bytes, str]:
        fc = self.generate_forecast(scope=scope, target_id=target_id, forecast_date=forecast_date)
        eval_path = self.cfg.paths.reports_dir / "evaluation_summary.json"
        eval_summary = (
            json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else None
        )
        pdf_bytes = build_demand_forecast_pdf(fc, eval_summary=eval_summary)
        fname = f"gridsmart_demand_forecast_report_{scope}_{forecast_date}.pdf"
        return pdf_bytes, fname

    def send_email(
        self, *, request_id: str, recipient_email: str, allow_duplicate: bool = False
    ) -> dict[str, Any]:
        if not self._last_opt:
            self.optimize_building()
        opt_data = self._last_opt or {}
        recs = opt_data.get("device_recommendations", [])
        match = [r for r in recs if r["request_id"] == request_id]
        if not match:
            shifted = [r for r in recs if r["was_shifted"]]
            if not shifted:
                raise KeyError("No rescheduled recommendation available for email.")
            rec = shifted[0]
        else:
            rec = match[0]
        return send_recommendation_email(
            recipient_email=recipient_email,
            recommendation=rec,
            cfg=self.cfg,
            allow_duplicate=allow_duplicate,
        )

    def preview_email(self, request_id: str) -> dict[str, Any]:
        if not self._last_opt:
            self.optimize_building()
        opt_data = self._last_opt or {}
        recs = opt_data.get("device_recommendations", [])
        match = [r for r in recs if r["request_id"] == request_id]
        rec = match[0] if match else next((r for r in recs if r["was_shifted"]), recs[0])
        subj, body = compose_recommendation_email(rec)
        return {"request_id": rec["request_id"], "subject": subj, "body": body}

    def get_email_logs(self) -> list[dict[str, Any]]:
        log_path = self.cfg.paths.metadata_dir / "email_delivery_logs.json"
        if not log_path.exists():
            return []
        return json.loads(log_path.read_text(encoding="utf-8"))

    def export_report(self, report_id: str, fmt: str = "csv") -> tuple[bytes, str, str]:
        if report_id == "building_consumption":
            df = self._df("hbld", "hourly_building_consumption.parquet").copy()
        elif report_id == "flat_consumption":
            hf = self._df("hflat", "hourly_flat_consumption.parquet")
            cut = pd.to_datetime(hf["timestamp_start"]).max() - pd.Timedelta(days=7)
            df = hf[pd.to_datetime(hf["timestamp_start"]) >= cut].copy()
        elif report_id == "appliances_inventory":
            df = self._df("apps", "appliances_master.parquet").copy()
        elif report_id == "data_quality":
            dq = json.loads(
                (self.cfg.paths.reports_dir / "data_quality_report.json").read_text(
                    encoding="utf-8"
                )
            )
            rows = [
                {"section": k, "metric": mk, "value": mv}
                for k, v in dq.items()
                if isinstance(v, dict)
                for mk, mv in v.items()
            ]
            df = pd.DataFrame(rows)
        elif report_id == "model_comparison":
            df = pd.read_csv(self.cfg.paths.reports_dir / "model_comparison.csv")
        elif report_id == "per_flat_accuracy":
            df = pd.read_parquet(self.cfg.paths.reports_dir / "per_flat_evaluation.parquet")
        elif report_id == "optimization_recommendations":
            if not self._last_opt:
                self.optimize_building()
            df = pd.DataFrame((self._last_opt or {}).get("device_recommendations", []))
        else:
            raise KeyError(f"Unknown report_id: {report_id}")

        if fmt == "xlsx":
            buf = io.BytesIO()
            df.to_excel(buf, index=False, sheet_name="GridSmartFinal")
            return (
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"gridsmart_final_{report_id}.xlsx",
            )
        return (
            df.to_csv(index=False).encode("utf-8"),
            "text/csv",
            f"gridsmart_final_{report_id}.csv",
        )
