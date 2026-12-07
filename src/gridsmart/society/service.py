"""Backend service layer for GreenView Residency (Environment B)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from gridsmart.society.config import DemoSocietySettings, load_demo_society_settings
from gridsmart.society.milp_society import OptimizationMode, run_society_milp_optimization


class SocietyService:
    """Self-contained service for the 200-flat GreenView Residency simulation."""

    def __init__(self, cfg: DemoSocietySettings | None = None) -> None:
        self.cfg = cfg or load_demo_society_settings()
        self._cache: dict[str, Any] = {}
        self._last_forecast: dict[str, Any] | None = None
        self._last_optimization: dict[str, Any] | None = None

    def _p(self, rel: str) -> Path:
        return self.cfg.paths.processed_dir / rel

    def _load_df(self, key: str, filename: str) -> pd.DataFrame:
        if key not in self._cache:
            path = self._p(filename)
            if not path.exists():
                raise FileNotFoundError(f"Society processed dataset missing: {path}")
            self._cache[key] = pd.read_parquet(path)
        return self._cache[key]

    def _tariff_map(self) -> dict[int, float]:
        t_map: dict[int, float] = {}
        for band in self.cfg.tariffs_inr_per_kwh.values():
            for h in band.hours:
                t_map[int(h)] = float(band.rate)
        if not t_map:
            for h in range(24):
                t_map[h] = 4.5 if h < 6 else (10.8 if 18 <= h <= 21 else 7.2)
        return t_map

    def get_overview(self, selected_date: str | None = None) -> dict[str, Any]:
        soc = self._load_df("society", "society_master.parquet").iloc[0].to_dict()
        blds = self._load_df("buildings", "buildings_master.parquet").copy()
        flats = self._load_df("flats", "flats_master.parquet")
        apps = self._load_df("appliances", "appliances_master.parquet")
        hsoc = self._load_df("hsoc", "hourly_society_consumption.parquet")
        hbld = self._load_df("hbld", "hourly_building_consumption.parquet")

        hsoc_ts = pd.to_datetime(hsoc["timestamp_start"])
        if selected_date:
            day_mask = hsoc_ts.dt.strftime("%Y-%m-%d") == selected_date
            if not day_mask.any():
                day_mask = hsoc_ts.dt.strftime("%Y-%m-%d") == hsoc_ts.max().strftime("%Y-%m-%d")
        else:
            latest_day = hsoc_ts.max().strftime("%Y-%m-%d")
            day_mask = hsoc_ts.dt.strftime("%Y-%m-%d") == latest_day

        day_soc = hsoc[day_mask].sort_values("timestamp_start")
        active_date = pd.to_datetime(day_soc["timestamp_start"].iloc[0]).strftime("%Y-%m-%d")

        hbld_ts = pd.to_datetime(hbld["timestamp_start"])
        day_bld = hbld[hbld_ts.dt.strftime("%Y-%m-%d") == active_date]

        bld_cards: list[dict[str, Any]] = []
        for b in blds.to_dict(orient="records"):
            bid = str(b["Building_ID"])
            b_slice = day_bld[day_bld["Building_ID"] == bid]
            b_flats = flats[flats["Building_ID"] == bid]
            bld_cards.append(
                {
                    "building_id": bid,
                    "building_name": str(b["Building_Name"]),
                    "floors": int(b["Number_of_Floors"]),
                    "flats": int(b["Number_of_Flats"]),
                    "participating_flats": int(b_flats["Flexible_Load_Participation"].sum()),
                    "configured_capacity_kw": float(b["Configured_Capacity_kW"]),
                    "common_area_meter_id": str(b["Common_Area_Meter_ID"]),
                    "daily_kwh": round(float(b_slice["total_energy_kwh"].sum()), 2),
                    "peak_kw": round(float(b_slice["total_power_kw"].max()), 2)
                    if len(b_slice)
                    else 0.0,
                    "common_area_kwh": round(float(b_slice["common_area_kw"].sum()), 2),
                }
            )

        opted_in_flats = int(flats["Flexible_Load_Participation"].sum())
        return {
            "environment": "demo_society",
            "is_synthetic": True,
            "disclaimer": (
                "Simulated academic demonstration dataset (GreenView Residency). "
                "Does not represent real resident meters."
            ),
            "society_id": str(soc["Society_ID"]),
            "society_name": str(soc["Society_Name"]),
            "total_buildings": int(soc["Number_of_Buildings"]),
            "total_flats": int(soc["Number_of_Flats"]),
            "total_appliances": int(len(apps)),
            "flexible_appliances": int(apps["Is_Flexible"].sum()),
            "connected_meters": int(len(flats)) + int(len(blds)),
            "configured_grid_capacity_kw": float(soc["Configured_Grid_Capacity_kW"]),
            "active_date": active_date,
            "daily_consumption_kwh": round(float(day_soc["total_energy_kwh"].sum()), 2),
            "peak_demand_kw": round(float(day_soc["total_power_kw"].max()), 2),
            "common_area_daily_kwh": round(float(day_soc["common_area_kw"].sum()), 2),
            "optimization_participation_flats": opted_in_flats,
            "optimization_participation_pct": round(opted_in_flats / len(flats) * 100.0, 1),
            "latest_cost_savings_inr": (
                self._last_optimization["cost_savings_inr"] if self._last_optimization else None
            ),
            "buildings": bld_cards,
            "hourly_profile": [
                {
                    "timestamp": str(r["timestamp_start"]),
                    "hour": pd.to_datetime(r["timestamp_start"]).strftime("%H:%M"),
                    "total_kw": round(float(r["total_power_kw"]), 2),
                    "flats_kw": round(float(r["flats_power_kw"]), 2),
                    "common_area_kw": round(float(r["common_area_kw"]), 2),
                }
                for r in day_soc.to_dict(orient="records")
            ],
        }

    def list_flats(
        self,
        *,
        building: str | None = None,
        floor: int | None = None,
        flat_type: str | None = None,
        participation: bool | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        flats = self._load_df("flats", "flats_master.parquet").copy()
        res = self._load_df("residents", "residents_master.parquet")[
            ["Flat_ID", "Resident_Name", "Optimization_Consent"]
        ]
        apps = self._load_df("appliances", "appliances_master.parquet")
        meters = self._load_df("meters", "meters_master.parquet")[["Flat_ID", "Meter_Status"]]
        hflat = self._load_df("hflat", "hourly_flat_consumption.parquet")

        latest_day = pd.to_datetime(hflat["timestamp_start"]).max().strftime("%Y-%m-%d")
        day_flat = (
            hflat[pd.to_datetime(hflat["timestamp_start"]).dt.strftime("%Y-%m-%d") == latest_day]
            .groupby("Flat_ID", as_index=False)["energy_kwh"]
            .sum()
            .rename(columns={"energy_kwh": "daily_kwh"})
        )
        app_counts = apps.groupby("Flat_ID", as_index=False).agg(
            appliance_count=("Device_ID", "count"), flexible_count=("Is_Flexible", "sum")
        )

        merged = (
            flats.merge(res, on="Flat_ID", how="left")
            .merge(meters, on="Flat_ID", how="left")
            .merge(app_counts, on="Flat_ID", how="left")
            .merge(day_flat, on="Flat_ID", how="left")
        )

        if building and building != "ALL":
            merged = merged[
                (merged["Building_ID"] == building) | (merged["Building_Name"] == building)
            ]
        if floor is not None:
            merged = merged[merged["Floor_Number"] == int(floor)]
        if flat_type and flat_type != "ALL":
            merged = merged[merged["Flat_Type"] == flat_type]
        if participation is not None:
            merged = merged[merged["Flexible_Load_Participation"] == participation]
        if search:
            q = search.strip().lower()
            merged = merged[
                merged["Flat_Number"].str.lower().str.contains(q, na=False)
                | merged["Resident_Name"].str.lower().str.contains(q, na=False)
            ]

        rows = [
            {
                "flat_id": str(r["Flat_ID"]),
                "building_id": str(r["Building_ID"]),
                "building_name": str(r["Building_Name"]),
                "floor_number": int(r["Floor_Number"]),
                "flat_number": str(r["Flat_Number"]),
                "resident_name": str(r["Resident_Name"]),
                "flat_type": str(r["Flat_Type"]),
                "floor_area_sqft": int(r["Floor_Area_sqft"]),
                "occupants": int(r["Number_of_Occupants"]),
                "appliance_count": int(r["appliance_count"] or 0),
                "flexible_appliance_count": int(r["flexible_count"] or 0),
                "daily_kwh": round(float(r["daily_kwh"] or 0.0), 2),
                "optimization_participation": bool(r["Flexible_Load_Participation"]),
                "meter_status": str(r["Meter_Status"] or "active"),
            }
            for r in merged.sort_values(["Building_ID", "Floor_Number", "Flat_Number"]).to_dict(
                orient="records"
            )
        ]
        return {"total": len(rows), "reference_date": latest_day, "flats": rows}

    def get_flat_profile(self, flat_id: str) -> dict[str, Any]:
        flats = self._load_df("flats", "flats_master.parquet")
        match = flats[(flats["Flat_ID"] == flat_id) | (flats["Flat_Number"] == flat_id)]
        if match.empty:
            raise KeyError(f"Flat not found: {flat_id}")
        f_row = match.iloc[0].to_dict()
        fid = str(f_row["Flat_ID"])

        res = self._load_df("residents", "residents_master.parquet")
        r_row = res[res["Flat_ID"] == fid].iloc[0].to_dict()
        meters = self._load_df("meters", "meters_master.parquet")
        m_row = meters[meters["Flat_ID"] == fid].iloc[0].to_dict()
        apps = self._load_df("appliances", "appliances_master.parquet")
        f_apps = apps[apps["Flat_ID"] == fid].sort_values(
            ["Is_Flexible", "Priority"], ascending=[False, True]
        )

        hflat = self._load_df("hflat", "hourly_flat_consumption.parquet")
        fh = hflat[hflat["Flat_ID"] == fid].sort_values("timestamp_start").copy()
        fh["ts"] = pd.to_datetime(fh["timestamp_start"])
        max_ts = fh["ts"].max()
        daily_kwh = float(fh[fh["ts"] > max_ts - pd.Timedelta(hours=24)]["energy_kwh"].sum())
        weekly_kwh = float(fh[fh["ts"] > max_ts - pd.Timedelta(days=7)]["energy_kwh"].sum())
        monthly_kwh = float(fh[fh["ts"] > max_ts - pd.Timedelta(days=30)]["energy_kwh"].sum())

        last_48h = fh.tail(48)
        rates = self._tariff_map()
        est_daily_charge = float(
            sum(
                float(r["energy_kwh"]) * rates.get(pd.to_datetime(r["timestamp_start"]).hour, 7.2)
                for r in fh.tail(24).to_dict(orient="records")
            )
        )

        # Predict next 24h for this flat using shared flat model if available
        fc_points = self._predict_flat_24h(fid, fh, f_row)

        recs = []
        if self._last_optimization:
            recs = [
                r for r in self._last_optimization["device_recommendations"] if r["flat_id"] == fid
            ]

        return {
            "is_synthetic": True,
            "contact_disclaimer": (
                "Fictional demonstration resident profile & non-dialable contact info."
            ),
            "flat": {
                "flat_id": fid,
                "flat_number": str(f_row["Flat_Number"]),
                "building_name": str(f_row["Building_Name"]),
                "floor_number": int(f_row["Floor_Number"]),
                "flat_type": str(f_row["Flat_Type"]),
                "floor_area_sqft": int(f_row["Floor_Area_sqft"]),
                "occupants": int(f_row["Number_of_Occupants"]),
                "occupancy_status": str(f_row["Occupancy_Status"]),
                "sanctioned_load_kw": float(f_row["Sanctioned_Load_kW"]),
                "maximum_allowed_load_kw": float(f_row["Maximum_Allowed_Load_kW"]),
                "optimization_participation": bool(f_row["Flexible_Load_Participation"]),
            },
            "resident": {
                "resident_id": str(r_row["Resident_ID"]),
                "resident_name": str(r_row["Resident_Name"]),
                "phone_number": str(r_row["Phone_Number"]),
                "email_id": str(r_row["Email_ID"])
                if pd.notna(r_row["Email_ID"])
                else "Not provided",
                "family_members": int(r_row["Number_of_Family_Members"]),
                "optimization_consent": bool(r_row["Optimization_Consent"]),
                "notification_preference": str(r_row["Notification_Preference"]),
            },
            "meter": {
                "meter_id": str(m_row["Meter_ID"]),
                "meter_type": str(m_row["Meter_Type"]),
                "meter_status": str(m_row["Meter_Status"]),
                "interval_minutes": int(m_row["Reading_Interval_Minutes"]),
            },
            "consumption": {
                "daily_kwh": round(daily_kwh, 2),
                "weekly_kwh": round(weekly_kwh, 2),
                "monthly_kwh": round(monthly_kwh, 2),
                "estimated_daily_charge_inr": round(est_daily_charge, 2),
            },
            "appliances": [
                {
                    "device_id": str(a["Device_ID"]),
                    "device_name": str(a["Device_Name"]),
                    "category": str(a["Device_Category"]),
                    "quantity": int(a["Device_Quantity"]),
                    "rated_power_kw": float(a["Rated_Power_kW"]),
                    "operating_power_kw": float(a["Typical_Operating_Power_kW"]),
                    "duration_hours": float(a["Typical_Operating_Duration_Hours"]),
                    "required_energy_kwh": float(a["Required_Energy_kWh"]),
                    "is_flexible": bool(a["Is_Flexible"]),
                    "is_interruptible": bool(a["Is_Interruptible"]),
                    "allowed_window": (
                        f"{a['Earliest_Operating_Time']} – {a['Latest_Completion_Time']}"
                    ),
                    "consent": bool(a["Optimization_Consent"]),
                }
                for a in f_apps.to_dict(orient="records")
            ],
            "historical_series": [
                {
                    "timestamp": str(r["timestamp_start"]),
                    "hour": pd.to_datetime(r["timestamp_start"]).strftime("%m-%d %H:%M"),
                    "power_kw": round(float(r["avg_power_kw"]), 3),
                }
                for r in last_48h.to_dict(orient="records")
            ],
            "predicted_series": fc_points,
            "optimization_recommendations": recs,
            "estimated_cost_savings_inr": round(
                sum(float(r["estimated_cost_savings_inr"]) for r in recs), 2
            ),
        }

    def _predict_flat_24h(
        self, fid: str, fh: pd.DataFrame, f_row: dict[str, Any]
    ) -> list[dict[str, Any]]:
        model_path = self.cfg.paths.models_dir / "flat_shared_model.joblib"
        if not model_path.exists() or len(fh) < 168:
            return []
        bundle = joblib.load(model_path)
        model = bundle["model"]
        feat_cols = bundle["feature_cols"]
        weather = self._load_df("weather", "weather_hourly.parquet").copy()
        weather["ts"] = pd.to_datetime(weather["Timestamp"])
        w_map = weather.set_index("ts")["Temperature_C"].to_dict()

        last_ts = pd.to_datetime(fh["timestamp_start"].iloc[-1])
        hist_vals = fh["avg_power_kw"].tolist()
        out: list[dict[str, Any]] = []
        for step in range(1, 25):
            t_cur = last_ts + pd.Timedelta(hours=step)
            lag1 = hist_vals[-1]
            lag24 = hist_vals[-24] if len(hist_vals) >= 24 else lag1
            lag168 = hist_vals[-168] if len(hist_vals) >= 168 else lag24
            roll24 = float(np.mean(hist_vals[-24:]))
            row_x = pd.DataFrame(
                [
                    {
                        "lag_1h": lag1,
                        "lag_24h": lag24,
                        "lag_168h": lag168,
                        "roll_mean_24h": roll24,
                        "Floor_Area_sqft": float(f_row["Floor_Area_sqft"]),
                        "Number_of_Occupants": float(f_row["Number_of_Occupants"]),
                        "Sanctioned_Load_kW": float(f_row["Sanctioned_Load_kW"]),
                        "Temperature_C": float(w_map.get(t_cur, 28.0)),
                        "hour_sin": float(np.sin(2 * np.pi * t_cur.hour / 24.0)),
                        "hour_cos": float(np.cos(2 * np.pi * t_cur.hour / 24.0)),
                        "is_weekend": float(1.0 if t_cur.dayofweek >= 5 else 0.0),
                    }
                ]
            )[feat_cols]
            pred = max(0.05, float(model.predict(row_x)[0]))
            hist_vals.append(pred)
            out.append(
                {
                    "timestamp": t_cur.strftime("%Y-%m-%d %H:%M:%S"),
                    "hour": t_cur.strftime("%H:%M"),
                    "predicted_kw": round(pred, 3),
                }
            )
        return out

    def generate_forecast(
        self,
        *,
        scope: str = "society",
        target_id: str | None = None,
        forecast_date: str = "2026-05-15",
    ) -> dict[str, Any]:
        """Generate 24-hour demand forecast for society, building, or flat."""
        weather = self._load_df("weather", "weather_hourly.parquet").copy()
        occ = self._load_df("occ", "occupancy_hourly.parquet").copy()
        weather["ts"] = pd.to_datetime(weather["Timestamp"])
        occ["ts"] = pd.to_datetime(occ["Timestamp"])
        w_map = weather.set_index("ts")[["Temperature_C", "Humidity_Pct"]].to_dict(orient="index")
        o_map = occ.set_index("ts")["Estimated_Home_Occupancy_Ratio"].to_dict()

        if scope == "building" and target_id:
            hbld = self._load_df("hbld", "hourly_building_consumption.parquet")
            series = hbld[hbld["Building_ID"] == target_id].sort_values("timestamp_start").copy()
            target_col = "total_power_kw"
            bundle = joblib.load(self.cfg.paths.models_dir / "building_models.joblib")
            model = bundle["models"][target_id]
            feat_cols = bundle["feature_cols"]
        elif scope == "flat" and target_id:
            prof = self.get_flat_profile(target_id)
            preds = prof["predicted_series"]
            hist = prof["historical_series"][-24:]
            vals = [p["predicted_kw"] for p in preds]
            pk_idx = int(np.argmax(vals)) if vals else 0
            return {
                "scope": "flat",
                "target_id": target_id,
                "forecast_date": forecast_date,
                "is_synthetic": True,
                "disclaimer": "Synthetic demonstration forecast (flat-level shared XGBoost).",
                "peak_kw": round(max(vals), 2) if vals else 0.0,
                "peak_hour": preds[pk_idx]["hour"] if preds else "00:00",
                "avg_kw": round(float(np.mean(vals)), 2) if vals else 0.0,
                "total_kwh": round(float(np.sum(vals)), 2) if vals else 0.0,
                "historical": [{"hour": h["hour"], "actual_kw": h["power_kw"]} for h in hist],
                "predictions": preds,
            }
        else:
            series = (
                self._load_df("hsoc", "hourly_society_consumption.parquet")
                .sort_values("timestamp_start")
                .copy()
            )
            target_col = "total_power_kw"
            bundle = joblib.load(self.cfg.paths.models_dir / "society_model.joblib")
            model = bundle["model"]
            feat_cols = bundle["feature_cols"]

        series["ts"] = pd.to_datetime(series["timestamp_start"])
        origin_ts = pd.Timestamp(f"{forecast_date} 00:00:00")
        hist_df = series[series["ts"] < origin_ts].copy()
        if len(hist_df) < 168:
            hist_df = series.iloc[:168].copy()
        actual_day_df = series[
            (series["ts"] >= origin_ts) & (series["ts"] < origin_ts + pd.Timedelta(hours=24))
        ].copy()
        actual_map = actual_day_df.set_index("ts")[target_col].to_dict()

        hist_vals = hist_df[target_col].astype(float).tolist()
        preds_out: list[dict[str, Any]] = []
        for h in range(24):
            t_cur = origin_ts + pd.Timedelta(hours=h)
            w_row = w_map.get(t_cur, {"Temperature_C": 28.0, "Humidity_Pct": 55.0})
            occ_val = float(o_map.get(t_cur, 0.75))
            x_row = pd.DataFrame(
                [
                    {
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
                        "Temperature_C": float(w_row["Temperature_C"]),
                        "Humidity_Pct": float(w_row["Humidity_Pct"]),
                        "Estimated_Home_Occupancy_Ratio": occ_val,
                    }
                ]
            )[feat_cols]
            pred_kw = max(10.0, float(model.predict(x_row)[0]))
            hist_vals.append(pred_kw)
            act = actual_map.get(t_cur)
            preds_out.append(
                {
                    "timestamp": t_cur.strftime("%Y-%m-%d %H:%M:%S"),
                    "hour": t_cur.strftime("%H:%M"),
                    "predicted_kw": round(pred_kw, 2),
                    "actual_kw": round(float(act), 2) if act is not None else None,
                }
            )

        pred_vals = [p["predicted_kw"] for p in preds_out]
        pk_idx = int(np.argmax(pred_vals))
        last_24_hist = hist_df.tail(24)
        res = {
            "scope": scope,
            "target_id": target_id or self.cfg.society.society_id,
            "forecast_date": forecast_date,
            "execution_mode": "future_forecast" if actual_day_df.empty else "historical_replay",
            "is_synthetic": True,
            "disclaimer": (
                "Forecast generated from synthetic GreenView Residency simulation data "
                "(does not claim real-world meter accuracy)."
            ),
            "peak_kw": round(max(pred_vals), 2),
            "peak_hour": preds_out[pk_idx]["hour"],
            "avg_kw": round(float(np.mean(pred_vals)), 2),
            "total_kwh": round(float(np.sum(pred_vals)), 2),
            "historical": [
                {
                    "timestamp": str(r["timestamp_start"]),
                    "hour": pd.to_datetime(r["timestamp_start"]).strftime("%H:%M"),
                    "actual_kw": round(float(r[target_col]), 2),
                }
                for r in last_24_hist.to_dict(orient="records")
            ],
            "predictions": preds_out,
        }
        if scope == "society":
            self._last_forecast = res
        return res

    def get_model_performance(self) -> dict[str, Any]:
        r_dir = self.cfg.paths.reports_dir
        summary = json.loads((r_dir / "evaluation_summary.json").read_text(encoding="utf-8"))
        comp = pd.read_csv(r_dir / "model_comparison.csv").to_dict(orient="records")
        history = json.loads((r_dir / "training_history.json").read_text(encoding="utf-8"))
        preds = pd.read_csv(r_dir / "test_predictions.csv").head(72).to_dict(orient="records")
        return {
            **summary,
            "model_comparison": comp,
            "training_history": history,
            "sample_test_predictions": preds,
        }

    def optimize_society(
        self,
        *,
        forecast_date: str = "2026-05-15",
        mode: OptimizationMode = "balanced",
        allowed_buildings: list[str] | None = None,
        allowed_categories: list[str] | None = None,
        grid_capacity_kw: float | None = None,
        building_capacity_kw: float | None = None,
    ) -> dict[str, Any]:
        if not self._last_forecast or self._last_forecast["forecast_date"] != forecast_date:
            self.generate_forecast(scope="society", forecast_date=forecast_date)
        forecast_data = self._last_forecast or {}
        hourly_total = [float(p["predicted_kw"]) for p in forecast_data["predictions"]]

        out = run_society_milp_optimization(
            forecast_date=forecast_date,
            hourly_total_demand_kw=hourly_total,
            requests_df=self._load_df("reqs", "flexible_requests.parquet"),
            flats_df=self._load_df("flats", "flats_master.parquet"),
            residents_df=self._load_df("residents", "residents_master.parquet"),
            appliances_df=self._load_df("appliances", "appliances_master.parquet"),
            tariff_map=self._tariff_map(),
            mode=mode,
            allowed_buildings=allowed_buildings,
            allowed_categories=allowed_categories,
            grid_capacity_kw=grid_capacity_kw,
            building_capacity_kw=building_capacity_kw,
        )
        res = {
            "optimization_id": out.optimization_id,
            "forecast_date": out.forecast_date,
            "mode": out.mode,
            "status": out.status,
            "solve_time_seconds": out.solve_time_seconds,
            "is_valid": out.is_valid,
            "constraint_violations": out.constraint_violations,
            "original_peak_kw": out.original_peak_kw,
            "optimized_peak_kw": out.optimized_peak_kw,
            "peak_reduction_kw": out.peak_reduction_kw,
            "peak_reduction_pct": out.peak_reduction_pct,
            "original_cost_inr": out.original_cost_inr,
            "optimized_cost_inr": out.optimized_cost_inr,
            "cost_savings_inr": out.cost_savings_inr,
            "cost_savings_pct": out.cost_savings_pct,
            "total_energy_before_kwh": out.total_energy_before_kwh,
            "total_energy_after_kwh": out.total_energy_after_kwh,
            "participating_flats": out.participating_flats,
            "total_eligible_devices": out.total_eligible_devices,
            "rescheduled_devices": out.rescheduled_devices,
            "hourly_timestamps": out.hourly_timestamps,
            "tariff_rates_inr": out.tariff_rates_inr,
            "fixed_background_kw": out.fixed_background_kw,
            "original_flexible_kw": out.original_flexible_kw,
            "optimized_flexible_kw": out.optimized_flexible_kw,
            "original_total_kw": out.original_total_kw,
            "optimized_total_kw": out.optimized_total_kw,
            "building_summaries": out.building_summaries,
            "device_recommendations": out.device_recommendations,
            "notifications": out.notifications,
            "is_synthetic": True,
        }
        self._last_optimization = res
        return res

    def get_reports_summary(self) -> dict[str, Any]:
        dq_path = self.cfg.paths.reports_dir / "data_quality_report.json"
        dq = json.loads(dq_path.read_text(encoding="utf-8")) if dq_path.exists() else {}
        return {
            "is_synthetic": True,
            "disclaimer": "All demonstration society reports reflect synthetic simulation data.",
            "data_quality": dq,
            "available_downloads": [
                {"id": "society_consumption", "label": "Society Hourly Consumption"},
                {"id": "building_consumption", "label": "Building Hourly Consumption"},
                {"id": "flat_consumption", "label": "Flat Hourly Consumption (Latest 7 Days)"},
                {"id": "appliances_inventory", "label": "Appliance Inventory (200 Flats)"},
                {"id": "model_comparison", "label": "Model Comparison & Accuracy"},
                {
                    "id": "optimization_recommendations",
                    "label": "Flat-Wise Optimization & Cost Savings",
                },
            ],
        }

    def build_download_bytes(self, report_id: str, fmt: str = "csv") -> tuple[bytes, str, str]:
        if report_id == "society_consumption":
            df = self._load_df("hsoc", "hourly_society_consumption.parquet").copy()
        elif report_id == "building_consumption":
            df = self._load_df("hbld", "hourly_building_consumption.parquet").copy()
        elif report_id == "flat_consumption":
            hflat = self._load_df("hflat", "hourly_flat_consumption.parquet")
            cutoff = pd.to_datetime(hflat["timestamp_start"]).max() - pd.Timedelta(days=7)
            df = hflat[pd.to_datetime(hflat["timestamp_start"]) >= cutoff].copy()
        elif report_id == "appliances_inventory":
            df = self._load_df("appliances", "appliances_master.parquet").copy()
        elif report_id == "model_comparison":
            df = pd.read_csv(self.cfg.paths.reports_dir / "model_comparison.csv")
        elif report_id == "optimization_recommendations":
            if not self._last_optimization:
                self.optimize_society()
            opt_data = self._last_optimization or {}
            df = pd.DataFrame(opt_data["device_recommendations"])
        else:
            raise KeyError(f"Unknown report_id: {report_id}")

        if fmt == "xlsx":
            buf = io.BytesIO()
            df.to_excel(buf, index=False, sheet_name="GridSmartReport")
            return (
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"gridsmart_demo_{report_id}.xlsx",
            )
        return (
            df.to_csv(index=False).encode("utf-8"),
            "text/csv",
            f"gridsmart_demo_{report_id}.csv",
        )
