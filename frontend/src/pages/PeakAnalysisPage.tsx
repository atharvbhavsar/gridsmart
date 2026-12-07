import { useEffect, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState, ErrorBanner, KpiCard, LoadingState } from "../components/StatePanel";
import { ProvenanceTag, RiskBadge } from "../components/StatusBadge";
import { useAppState } from "../context/AppStateContext";
import type { RiskLevel } from "../types/api";
import { formatKw, formatShortHour } from "../utils/formatting";

const RISK_FILL: Record<RiskLevel, string> = {
  normal: "#10b981",
  high: "#f59e0b",
  critical: "#f97316",
  overload: "#e11d48",
  unknown_capacity: "#64748b",
};

export function PeakAnalysisPage() {
  const { client, activeForecast, activePeakAnalysis, setActivePeakAnalysis } = useAppState();
  const [capacityInput, setCapacityInput] = useState<string>("360000");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const runPeakCheck = async (capOverride?: number | null) => {
    if (!activeForecast) return;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setLoading(true);
    setError(null);
    try {
      const res = await client.getForecastPeaks(activeForecast.run_id, capOverride, ctrl.signal);
      if (!ctrl.signal.aborted) {
        setActivePeakAnalysis(res);
      }
    } catch (err) {
      if (!ctrl.signal.aborted) {
        setError(err instanceof Error ? err.message : "Peak analysis failed");
      }
    } finally {
      if (!ctrl.signal.aborted) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    if (activeForecast && !activePeakAnalysis) {
      void runPeakCheck(null);
    }
    return () => abortRef.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeForecast?.run_id]);

  if (!activeForecast) {
    return (
      <EmptyState
        title="No forecast selected for peak analysis"
        description="First generate or select a 24-hour forecast on the Forecasting page."
      />
    );
  }

  const handleAnalyzeSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = capacityInput.trim();
    if (!trimmed) {
      void runPeakCheck(null);
      return;
    }
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setError("Simulated capacity must be a positive number in kW.");
      return;
    }
    void runPeakCheck(parsed);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Peak Demand &amp; Risk Analysis</h2>
          <p className="text-sm text-slate-600">
            Inspect hourly capacity utilization, tied maximum demand timestamps, grouped peak
            periods, and simulated threshold exceedances.
          </p>
        </div>
        <ProvenanceTag kind="simulated" />
      </div>

      <form
        onSubmit={handleAnalyzeSubmit}
        className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="min-w-[240px] flex-1">
          <label
            htmlFor="simulated-capacity-input"
            className="block text-xs font-semibold text-slate-700"
          >
            Simulated Reference Capacity (kW)
          </label>
          <input
            id="simulated-capacity-input"
            type="number"
            step="any"
            min="1"
            value={capacityInput}
            onChange={(e) => setCapacityInput(e.target.value)}
            className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900"
          />
        </div>
        <button
          type="submit"
          disabled={loading}
          className="rounded-md bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-700 disabled:opacity-60"
        >
          {loading ? "Analyzing..." : "Analyze Peaks"}
        </button>
      </form>

      {error && <ErrorBanner title="Peak detection error" message={error} />}
      {loading && <LoadingState label="Computing hourly utilization and peak periods..." />}

      {activePeakAnalysis && !loading && (
        <>
          <div
            role="note"
            className="rounded-lg border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950"
          >
            <strong className="font-semibold">
              {activePeakAnalysis.is_simulated_capacity
                ? "Simulated Capacity Notice: "
                : "Capacity Status: "}
            </strong>
            {activePeakAnalysis.capacity_disclaimer} ({activePeakAnalysis.capacity_label})
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Maximum Predicted Demand"
              value={formatKw(activePeakAnalysis.peak_kw)}
              subtext={`Tied hour(s): ${activePeakAnalysis.peak_horizon_steps.join(", ")}`}
              badge={
                <RiskBadge
                  risk={activePeakAnalysis.overall_risk_level}
                  isSimulated={activePeakAnalysis.is_simulated_capacity}
                />
              }
            />
            <KpiCard
              label="Load Factor"
              value={
                activePeakAnalysis.load_factor != null
                  ? activePeakAnalysis.load_factor.toFixed(4)
                  : "Undefined"
              }
              subtext={`Avg: ${formatKw(activePeakAnalysis.average_kw)} | Min: ${formatKw(activePeakAnalysis.min_kw)}`}
            />
            <KpiCard
              label="Max Utilization"
              value={
                activePeakAnalysis.max_utilization_pct != null
                  ? `${activePeakAnalysis.max_utilization_pct.toFixed(2)}%`
                  : "Unknown Capacity"
              }
              subtext={
                activePeakAnalysis.configured_capacity_kw != null
                  ? `Ref: ${formatKw(activePeakAnalysis.configured_capacity_kw)}`
                  : "No capacity configured"
              }
            />
            <KpiCard
              label="Exceedance Hours"
              value={`${activePeakAnalysis.exceedance_hour_count} hour(s)`}
              subtext={
                activePeakAnalysis.max_excess_kw != null
                  ? `Max excess: ${formatKw(activePeakAnalysis.max_excess_kw)}`
                  : "Utilization omitted"
              }
            />
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
            <h3 className="mb-3 text-sm font-semibold text-slate-900">
              Hourly Utilization (%) &amp; Risk Classification
            </h3>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={activePeakAnalysis.hourly_assessments.map((a) => ({
                    hour: formatShortHour(a.timestamp_start),
                    utilization_pct:
                      a.utilization_pct != null ? Number(a.utilization_pct.toFixed(2)) : 0,
                    predicted_kw: a.predicted_kw,
                    risk_level: a.risk_level,
                  }))}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} unit="%" />
                  <Tooltip />
                  <ReferenceLine y={75} stroke="#d97706" strokeDasharray="4 4" label="75% High" />
                  <ReferenceLine
                    y={90}
                    stroke="#ea580c"
                    strokeDasharray="4 4"
                    label="90% Critical"
                  />
                  <ReferenceLine y={100} stroke="#dc2626" label="100% Cap" />
                  <Bar dataKey="utilization_pct" name="Simulated Utilization (%)">
                    {activePeakAnalysis.hourly_assessments.map((entry) => (
                      <Cell key={entry.horizon_step} fill={RISK_FILL[entry.risk_level]} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900">
                Detected High-Risk Peak Periods ({activePeakAnalysis.peak_periods.length})
              </h3>
              {activePeakAnalysis.peak_periods.length === 0 ? (
                <p className="mt-2 text-xs text-slate-600">
                  No consecutive high-risk periods detected under current threshold configuration.
                </p>
              ) : (
                <div className="mt-3 overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-xs">
                    <thead className="bg-slate-50 text-left font-semibold text-slate-700">
                      <tr>
                        <th className="px-2 py-2">Period</th>
                        <th className="px-2 py-2">Window</th>
                        <th className="px-2 py-2">Duration</th>
                        <th className="px-2 py-2">Peak Load</th>
                        <th className="px-2 py-2">Max Risk</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {activePeakAnalysis.peak_periods.map((p) => (
                        <tr key={p.period_id}>
                          <td className="px-2 py-2">#{p.period_id}</td>
                          <td className="px-2 py-2">
                            {formatShortHour(p.start_timestamp)}–{formatShortHour(p.last_hour_start)}
                          </td>
                          <td className="px-2 py-2">{p.duration_hours}h</td>
                          <td className="px-2 py-2">{formatKw(p.peak_kw)}</td>
                          <td className="px-2 py-2">
                            <RiskBadge
                              risk={p.highest_risk_level}
                              isSimulated={activePeakAnalysis.is_simulated_capacity}
                            />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900">
                Warnings &amp; Exceedances ({activePeakAnalysis.warnings.length})
              </h3>
              <ul className="mt-3 space-y-2 text-xs">
                {activePeakAnalysis.warnings.map((w, idx) => (
                  <li
                    key={`${w.code}-${idx}`}
                    className="rounded border border-slate-200 bg-slate-50 p-2.5"
                  >
                    <p className="font-mono font-semibold text-slate-900">
                      {w.code} ({w.severity.toUpperCase()})
                    </p>
                    <p className="mt-0.5 text-slate-700">{w.message}</p>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
