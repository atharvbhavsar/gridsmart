import { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import {
  EmptyState,
  ErrorBanner,
  KpiCard,
  LoadingState,
} from "../components/StatePanel";
import { ProvenanceTag, RiskBadge, SolverStatusBadge } from "../components/StatusBadge";
import { useAppState } from "../context/AppStateContext";
import type { HistoryPoint } from "../types/api";
import { formatKw, formatKwh, formatShortHour } from "../utils/formatting";

export function OverviewPage({ onNavigate }: { onNavigate: (tab: string) => void }) {
  const {
    client,
    activeDataset,
    activeForecast,
    activePeakAnalysis,
    activeOptimization,
    readyState,
    bootLoading,
    bootError,
    refreshBoot,
  } = useAppState();

  const [latestPoint, setLatestPoint] = useState<HistoryPoint | null>(null);
  const [histError, setHistError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeDataset) return;
    const ctrl = new AbortController();
    setHistError(null);

    const loadLatest = async () => {
      try {
        const offset = Math.max(0, activeDataset.row_count - 1);
        const res = await client.getHistory(
          { dataset_id: activeDataset.dataset_id, limit: 1, offset },
          ctrl.signal
        );
        if (!ctrl.signal.aborted) {
          setLatestPoint(res.items[res.items.length - 1] ?? null);
        }
      } catch (err) {
        if (!ctrl.signal.aborted) {
          setHistError(err instanceof Error ? err.message : "Failed to fetch latest observation");
        }
      }
    };
    void loadLatest();
    return () => ctrl.abort();
  }, [client, activeDataset]);

  if (bootLoading) {
    return <LoadingState label="Connecting to GridSmart backend..." />;
  }

  const peakPoint = activeForecast
    ? activeForecast.predictions.reduce(
        (best, cur) => (cur.predicted_kw > best.predicted_kw ? cur : best),
        activeForecast.predictions[0]!
      )
    : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-slate-900">System Overview</h2>
          <p className="text-sm text-slate-600">
            End-to-end summary grounded strictly in live PostgreSQL records, forecasting runs, and
            MILP solver outputs.
          </p>
        </div>
        {readyState && (
          <span
            className={`rounded-full border px-3 py-1 text-xs font-semibold ${
              readyState.status === "ready"
                ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                : "border-rose-300 bg-rose-50 text-rose-900"
            }`}
          >
            Backend: {readyState.status.toUpperCase()}
          </span>
        )}
      </div>

      {bootError && <ErrorBanner message={bootError} onRetry={() => void refreshBoot()} />}
      {histError && <ErrorBanner title="History lookup failed" message={histError} />}

      {!activeDataset ? (
        <EmptyState
          title="No dataset registered in backend"
          description="Run the Module 05 PostgreSQL data loader to populate community hourly readings, then refresh."
        />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <KpiCard
              label="Latest Available Demand"
              value={latestPoint ? formatKw(latestPoint.avg_power_kw) : "Unavailable"}
              subtext={
                latestPoint
                  ? `Observed at ${latestPoint.timestamp_start} (archived dataset)`
                  : "No hourly observations returned"
              }
              badge={<ProvenanceTag kind="actual" />}
            />

            <KpiCard
              label="Predicted 24h Peak"
              value={
                activeForecast ? formatKw(activeForecast.summary_peak_kw) : "No Forecast Run"
              }
              subtext={
                peakPoint
                  ? `Peak hour: ${formatShortHour(peakPoint.timestamp_start)} (step ${peakPoint.horizon_step})`
                  : "Generate a forecast on the Forecasting tab"
              }
              badge={<ProvenanceTag kind="forecast" />}
            />

            <KpiCard
              label="Peak Timing & Risk"
              value={peakPoint ? peakPoint.timestamp_start : "Pending"}
              subtext={
                activePeakAnalysis
                  ? `${activePeakAnalysis.high_risk_hour_count} high-risk hour(s)`
                  : "Run peak analysis to evaluate capacity tiers"
              }
              badge={
                activePeakAnalysis ? (
                  <RiskBadge
                    risk={activePeakAnalysis.overall_risk_level}
                    isSimulated={activePeakAnalysis.is_simulated_capacity}
                  />
                ) : undefined
              }
            />

            <KpiCard
              label="MILP Optimized Peak"
              value={
                activeOptimization?.optimized_peak_kw != null
                  ? formatKw(activeOptimization.optimized_peak_kw)
                  : activeOptimization
                    ? `Status: ${activeOptimization.status.toUpperCase()}`
                    : "Not Optimized"
              }
              subtext={
                activeOptimization
                  ? `Scenario: ${activeOptimization.scenario_level} (${activeOptimization.device_comparisons.length} devices)`
                  : "Run MILP optimization on the Optimization tab"
              }
              badge={
                activeOptimization ? (
                  <SolverStatusBadge status={activeOptimization.status} />
                ) : (
                  <ProvenanceTag kind="optimized" />
                )
              }
            />

            <KpiCard
              label="Peak Demand Reduction"
              value={
                activeOptimization?.peak_reduction_kw != null
                  ? `${formatKw(activeOptimization.peak_reduction_kw)} (${(activeOptimization.peak_reduction_pct ?? 0).toFixed(2)}%)`
                  : "Pending"
              }
              subtext={
                activeOptimization
                  ? `Energy preserved: ${activeOptimization.flexible_energy_preserved ? "Yes" : "No"}`
                  : "Compare original vs MILP demand"
              }
              badge={<ProvenanceTag kind="simulated" />}
            />

            <KpiCard
              label="Dataset Freshness"
              value={activeDataset.end_timestamp}
              subtext={`${activeDataset.row_count.toLocaleString()} hourly rows | ${activeDataset.customer_count} simulated community customers`}
              badge={<ProvenanceTag kind="actual" />}
            />
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900">Quick Workflows</h3>
              <p className="mt-1 text-xs text-slate-600">
                Historical replay operates on archived UCI community load data and does not claim
                live physical grid metering.
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => onNavigate("forecasting")}
                  className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-700"
                >
                  Run 24h Forecast <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate("peaks")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
                >
                  Inspect Peak Risk
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate("optimization")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
                >
                  Run MILP Optimization
                </button>
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900">Active Provenance & Totals</h3>
              <dl className="mt-3 space-y-1.5 text-xs text-slate-700">
                <div className="flex justify-between">
                  <dt className="font-medium text-slate-500">Dataset ID</dt>
                  <dd className="font-mono">{activeDataset.dataset_id}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="font-medium text-slate-500">Active Forecast Run</dt>
                  <dd className="font-mono">{activeForecast ? activeForecast.run_id : "None"}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="font-medium text-slate-500">24h Forecast Energy</dt>
                  <dd>{activeForecast ? formatKwh(activeForecast.summary_total_kwh) : "N/A"}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="font-medium text-slate-500">Approved Model</dt>
                  <dd>{activeForecast ? activeForecast.model_version : "Pending run"}</dd>
                </div>
              </dl>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
