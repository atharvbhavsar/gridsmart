"""Peak demand detection, capacity utilization, and demand-risk classification engine."""

from __future__ import annotations

import uuid
from datetime import timedelta

import numpy as np

from gridsmart.exceptions import DataValidationError
from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.optimization.peak_config import PeakRiskSettings, RiskThresholdsConfig
from gridsmart.optimization.peak_schemas import (
    CapacityExceedanceEvent,
    DemandWarning,
    HourlyRiskAssessment,
    PeakAnalysisResult,
    PeakPeriod,
    RiskLevel,
)

_RISK_ORDER: dict[RiskLevel, int] = {
    "unknown_capacity": 0,
    "normal": 1,
    "high": 2,
    "critical": 3,
    "overload": 4,
}


def classify_utilization(utilization_pct: float, thresholds: RiskThresholdsConfig) -> RiskLevel:
    """Classify utilization %: Normal <75, High [75, 90), Critical [90, 100], Overload >100."""
    if utilization_pct < thresholds.high_pct:
        return "normal"
    if utilization_pct < thresholds.critical_pct:
        return "high"
    if utilization_pct <= thresholds.overload_pct:
        return "critical"
    return "overload"


def _group_contiguous_runs(items: list[HourlyRiskAssessment]) -> list[list[HourlyRiskAssessment]]:
    if not items:
        return []
    groups: list[list[HourlyRiskAssessment]] = [[items[0]]]
    for item in items[1:]:
        prev = groups[-1][-1]
        if (item.timestamp_start - prev.timestamp_start) == timedelta(hours=1):
            groups[-1].append(item)
        else:
            groups.append([item])
    return groups


def _build_warnings(
    *,
    capacity_kw: float | None,
    is_simulated: bool,
    thresholds: RiskThresholdsConfig,
    peak_timestamps: list,
    assessments: list[HourlyRiskAssessment],
    exceedance_events: list[CapacityExceedanceEvent],
) -> list[DemandWarning]:
    warnings: list[DemandWarning] = []
    if len(peak_timestamps) > 1:
        peak_hours = [a.horizon_step for a in assessments if a.is_peak_hour]
        warnings.append(
            DemandWarning(
                code="TIED_PEAK_TIMESTAMPS",
                severity="info",
                is_simulated=False,
                affected_hours=peak_hours,
                affected_timestamps=peak_timestamps,
                threshold_pct=None,
                message=(
                    f"{len(peak_timestamps)} hours tied for maximum predicted demand "
                    f"across horizon steps {peak_hours}."
                ),
            )
        )

    if capacity_kw is None:
        warnings.append(
            DemandWarning(
                code="CAPACITY_UNKNOWN",
                severity="info",
                is_simulated=False,
                affected_hours=[],
                affected_timestamps=[],
                threshold_pct=None,
                message=(
                    "Actual grid capacity is not configured; utilization percentages and "
                    "threshold risk classifications are omitted without claiming overload risk."
                ),
            )
        )
        return warnings

    prefix = "SIMULATED_" if is_simulated else ""
    scope = "simulated reference threshold" if is_simulated else "configured capacity"

    if exceedance_events:
        ov_items = [a for a in assessments if a.risk_level == "overload"]
        warnings.append(
            DemandWarning(
                code=f"{prefix}CAPACITY_EXCEEDANCE",
                severity="critical",
                is_simulated=is_simulated,
                affected_hours=[a.horizon_step for a in ov_items],
                affected_timestamps=[a.timestamp_start for a in ov_items],
                threshold_pct=thresholds.overload_pct,
                message=(
                    f"{len(ov_items)} hour(s) across {len(exceedance_events)} event(s) exceed "
                    f"{scope} ({capacity_kw:,.1f} kW, >{thresholds.overload_pct:.1f}%)."
                ),
            )
        )

    crit_items = [a for a in assessments if a.risk_level == "critical"]
    if crit_items:
        warnings.append(
            DemandWarning(
                code=f"{prefix}CRITICAL_UTILIZATION",
                severity="high",
                is_simulated=is_simulated,
                affected_hours=[a.horizon_step for a in crit_items],
                affected_timestamps=[a.timestamp_start for a in crit_items],
                threshold_pct=thresholds.critical_pct,
                message=(
                    f"{len(crit_items)} hour(s) reached critical utilization under {scope} "
                    f"({thresholds.critical_pct:.1f}% to {thresholds.overload_pct:.1f}%)."
                ),
            )
        )

    high_items = [a for a in assessments if a.risk_level == "high"]
    if high_items:
        warnings.append(
            DemandWarning(
                code=f"{prefix}HIGH_UTILIZATION",
                severity="warning",
                is_simulated=is_simulated,
                affected_hours=[a.horizon_step for a in high_items],
                affected_timestamps=[a.timestamp_start for a in high_items],
                threshold_pct=thresholds.high_pct,
                message=(
                    f"{len(high_items)} hour(s) reached high utilization under {scope} "
                    f"({thresholds.high_pct:.1f}% to <{thresholds.critical_pct:.1f}%)."
                ),
            )
        )

    if not exceedance_events and not crit_items and not high_items:
        warnings.append(
            DemandWarning(
                code="ALL_HOURS_NORMAL",
                severity="info",
                is_simulated=is_simulated,
                affected_hours=[],
                affected_timestamps=[],
                threshold_pct=thresholds.high_pct,
                message=f"All forecasted hours remain below {thresholds.high_pct:.1f}% of {scope}.",
            )
        )

    return warnings


def analyze_forecast_peaks(
    forecast: ForecastResponse,
    settings: PeakRiskSettings | None = None,
) -> PeakAnalysisResult:
    """Analyze a 24h ForecastResponse for peaks, ties, utilization, and risk periods."""
    cfg = settings or PeakRiskSettings()
    if not forecast.predictions:
        raise DataValidationError("ForecastResponse contains no predicted points")

    ordered: list[ForecastPoint] = sorted(forecast.predictions, key=lambda p: p.timestamp_start)
    loads = np.array([p.predicted_kw for p in ordered], dtype=np.float64)
    if not np.isfinite(loads).all() or (loads < 0.0).any():
        raise DataValidationError("Forecast predictions must be finite and non-negative")

    tol = cfg.thresholds.peak_tie_tolerance_kw
    peak_kw = float(np.max(loads))
    min_kw = float(np.min(loads))
    avg_kw = float(np.mean(loads))
    total_kwh = float(sum(p.predicted_kwh for p in ordered))

    peak_points = [p for p in ordered if abs(p.predicted_kw - peak_kw) <= tol]
    min_points = [p for p in ordered if abs(p.predicted_kw - min_kw) <= tol]

    if peak_kw > 0.0:
        load_factor: float | None = float(avg_kw / peak_kw)
        load_factor_status = "defined"
    else:
        load_factor = None
        load_factor_status = "undefined_zero_peak_demand"

    cap_kw = cfg.capacity.configured_capacity_kw
    capacity_known = cap_kw is not None
    is_sim = cfg.capacity.is_simulated_capacity if capacity_known else False
    cap_label = (
        cfg.capacity.capacity_label
        if capacity_known
        else "Unknown real grid capacity (not configured)"
    )
    disclaimer = (
        "Simulated demonstration capacity thresholds only; does not claim actual physical grid "
        "overload risk or feeder rating."
        if capacity_known and is_sim
        else (
            "Real grid capacity unknown; capacity utilization and threshold risk checks omitted."
            if not capacity_known
            else "Evaluated against configured reference capacity."
        )
    )

    assessments: list[HourlyRiskAssessment] = []
    for pt in ordered:
        is_peak = abs(pt.predicted_kw - peak_kw) <= tol
        if cap_kw is not None:
            util_pct: float | None = float((pt.predicted_kw / cap_kw) * 100.0)
            risk = classify_utilization(util_pct, cfg.thresholds)
            is_exc = bool(util_pct > cfg.thresholds.overload_pct)
        else:
            util_pct = None
            risk = "unknown_capacity"
            is_exc = False

        assessments.append(
            HourlyRiskAssessment(
                horizon_step=pt.horizon_step,
                timestamp_start=pt.timestamp_start,
                predicted_kw=pt.predicted_kw,
                is_peak_hour=is_peak,
                utilization_pct=util_pct,
                risk_level=risk,
                is_capacity_exceedance=is_exc,
            )
        )

    high_risk_items = [a for a in assessments if a.risk_level in {"high", "critical", "overload"}]
    exceed_items = [a for a in assessments if a.is_capacity_exceedance]

    peak_periods: list[PeakPeriod] = []
    for pid, grp in enumerate(_group_contiguous_runs(high_risk_items), start=1):
        grp_peak_item = max(grp, key=lambda x: x.predicted_kw)
        highest_lvl = max(grp, key=lambda x: _RISK_ORDER[x.risk_level]).risk_level
        peak_periods.append(
            PeakPeriod(
                period_id=pid,
                start_timestamp=grp[0].timestamp_start,
                last_hour_start=grp[-1].timestamp_start,
                duration_hours=len(grp),
                horizon_steps=[x.horizon_step for x in grp],
                peak_kw=grp_peak_item.predicted_kw,
                peak_timestamp=grp_peak_item.timestamp_start,
                mean_kw=float(np.mean([x.predicted_kw for x in grp])),
                max_utilization_pct=float(max(x.utilization_pct or 0.0 for x in grp)),
                highest_risk_level=highest_lvl,  # type: ignore[arg-type]
            )
        )

    exceedance_events: list[CapacityExceedanceEvent] = []
    if cap_kw is not None:
        for eid, grp in enumerate(_group_contiguous_runs(exceed_items), start=1):
            excess_vals = [x.predicted_kw - cap_kw for x in grp]
            exceedance_events.append(
                CapacityExceedanceEvent(
                    event_id=eid,
                    start_timestamp=grp[0].timestamp_start,
                    last_hour_start=grp[-1].timestamp_start,
                    duration_hours=len(grp),
                    horizon_steps=[x.horizon_step for x in grp],
                    max_predicted_kw=float(max(x.predicted_kw for x in grp)),
                    max_excess_kw=float(max(excess_vals)),
                    max_utilization_pct=float(max(x.utilization_pct or 0.0 for x in grp)),
                    total_excess_kwh=float(sum(excess_vals)),
                )
            )

    if capacity_known:
        overall_risk = max(assessments, key=lambda x: _RISK_ORDER[x.risk_level]).risk_level
        max_util: float | None = float(max(x.utilization_pct or 0.0 for x in assessments))
        max_excess: float | None = (
            float(max(e.max_excess_kw for e in exceedance_events)) if exceedance_events else 0.0
        )
    else:
        overall_risk = "unknown_capacity"
        max_util = None
        max_excess = None

    peak_ts_list = [p.timestamp_start for p in peak_points]
    warnings = _build_warnings(
        capacity_kw=cap_kw,
        is_simulated=is_sim,
        thresholds=cfg.thresholds,
        peak_timestamps=peak_ts_list,
        assessments=assessments,
        exceedance_events=exceedance_events,
    )

    cfg_key = (
        f"{forecast.run_id}|{cap_kw}|{is_sim}|{cfg.thresholds.high_pct}|"
        f"{cfg.thresholds.critical_pct}|{cfg.thresholds.overload_pct}"
    )
    analysis_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, cfg_key))

    return PeakAnalysisResult(
        analysis_id=analysis_id,
        run_id=forecast.run_id,
        dataset_id=forecast.dataset_id,
        model_version=forecast.model_version,
        forecast_strategy=forecast.forecast_strategy,
        execution_mode=forecast.execution_mode,
        forecast_origin=forecast.forecast_origin,
        horizon_hours=forecast.horizon_hours,
        peak_kw=peak_kw,
        peak_timestamps=peak_ts_list,
        peak_horizon_steps=[p.horizon_step for p in peak_points],
        min_kw=min_kw,
        min_timestamps=[p.timestamp_start for p in min_points],
        average_kw=avg_kw,
        total_kwh=total_kwh,
        load_factor=load_factor,
        load_factor_status=load_factor_status,
        configured_capacity_kw=cap_kw,
        capacity_known=capacity_known,
        is_simulated_capacity=is_sim,
        capacity_label=cap_label,
        capacity_disclaimer=disclaimer,
        overall_risk_level=overall_risk,
        high_risk_hour_count=len(high_risk_items),
        exceedance_hour_count=len(exceed_items),
        max_utilization_pct=max_util,
        max_excess_kw=max_excess,
        hourly_assessments=assessments,
        peak_periods=peak_periods,
        exceedance_events=exceedance_events,
        warnings=warnings,
    )
