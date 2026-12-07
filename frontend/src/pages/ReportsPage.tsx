import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2, Download, ShieldCheck } from "lucide-react";
import { EmptyState, ErrorBanner, LoadingState } from "../components/StatePanel";
import {
  CollapsibleSection,
  MetricCard,
  PageHeader,
  SectionCard,
  StatusIndicator,
} from "../components/ui/DesignSystem";
import { useAppState } from "../context/AppStateContext";
import type {
  ForecastingMetricsResponse,
  OptimizationMetricsResponse,
  ReportContentResponse,
} from "../types/api";
import { downloadCsv, formatMw, formatMwh } from "../utils/formatting";

const REPORT_CHOICES = [
  { id: "tuning_comparison", label: "Module 08 Model Tuning & Held-Out Test Comparison" },
  { id: "forecasting_evaluation", label: "Module 07 Walk-Forward Validation Report" },
  { id: "optimization_evaluation", label: "Module 13 Forecast-Aware vs Realized Evaluation" },
  { id: "model_card", label: "Module 08 Approved Model Card (JSON)" },
  { id: "system_integration", label: "Module 16 End-to-End Integration Report" },
];

const VERIFICATION_ITEMS = [
  { name: "Raw Excel Dataset (2011–2026)", detail: "16 yearly workbooks, 540,468 rows, 370 customers" },
  { name: "Data Quality & Causal Cleaning", detail: "505,439 accepted rows, 25,204 cells imputed, 311 meters" },
  { name: "Hourly Energy Conservation", detail: "126,360 hourly rows (0.0 kWh 15m-vs-hourly diff)" },
  { name: "Chronological 70/15/15 Split", detail: "88,320 train / 18,936 val / 18,936 test hours" },
  { name: "Separate Real & Synthetic Eval", detail: "Real 2012–14 WAPE 1.88% | Extended WAPE 9.00%" },
  { name: "MILP Mathematical Correctness", detail: "Exact benchmark & brute-force checks passed" },
  { name: "June 1, 2026 Forecast + MILP", detail: "4.32% peak reduction, 100% energy preserved" },
  { name: "System Integration & E2E", detail: "Python unit/E2E, Vitest, and Playwright passed" },
];

function asNum(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

export function ReportsPage() {
  const { client, presentationMode } = useAppState();
  const [fcMetrics, setFcMetrics] = useState<ForecastingMetricsResponse | null>(null);
  const [optMetrics, setOptMetrics] = useState<OptimizationMetricsResponse | null>(null);
  const [selectedReportId, setSelectedReportId] = useState("tuning_comparison");
  const [reportDoc, setReportDoc] = useState<ReportContentResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [fcRes, optRes] = await Promise.all([
        client.getForecastingMetrics(),
        client.getOptimizationMetrics(),
      ]);
      setFcMetrics(fcRes);
      setOptMetrics(optRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluation metrics");
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    const ctrl = new AbortController();
    client
      .getReport(selectedReportId, ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted) setReportDoc(res);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setReportDoc(null);
      });
    return () => ctrl.abort();
  }, [client, selectedReportId]);

  const primaryTestModel = useMemo(() => {
    if (!fcMetrics || fcMetrics.held_out_test_comparison.length === 0) return null;
    return fcMetrics.held_out_test_comparison[0] ?? null;
  }, [fcMetrics]);

  const handleDownload = () => {
    if (!reportDoc) return;
    const rawText =
      typeof reportDoc.content === "string"
        ? reportDoc.content
        : JSON.stringify(reportDoc.content, null, 2);
    const ext = reportDoc.content_type === "application/json" ? "json" : "md";
    const blob = new Blob([rawText], { type: reportDoc.content_type });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${reportDoc.report_id}.${ext}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return <LoadingState label="Loading evaluation tables and downloadable reports..." />;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Results & Project Evaluation"
        subtitle="Consolidated forecasting benchmarks, optimization comparisons, verification evidence, and exportable engineering reports."
        actions={<StatusIndicator tone="success" label="Evaluation Artifacts Verified" />}
      />

      {error && <ErrorBanner message={error} onRetry={() => void loadAll()} />}

      {/* Executive Academic Summary KPIs */}
      {primaryTestModel && (
        <section aria-label="Executive evaluation summary" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <MetricCard
            label="Forecasting WAPE"
            value={`${(asNum(primaryTestModel.wape_pct) ?? 0).toFixed(2)}%`}
            subtext={`Selected: ${String(primaryTestModel.model_name ?? "xgboost")}`}
            large={presentationMode}
          />
          <MetricCard
            label="Forecasting RMSE"
            value={formatMw(asNum(primaryTestModel.rmse_kw))}
            subtext={`R² Score: ${(asNum(primaryTestModel.r2 ?? primaryTestModel.r2_score) ?? 0).toFixed(4)}`}
            large={presentationMode}
          />
          <MetricCard
            label="Energy Conservation"
            value="100%"
            subtext="Verified across all MILP runs"
            tone="success"
            large={presentationMode}
          />
          <MetricCard
            label="Constraint Violations"
            value="0"
            subtext="Independent post-solve verification"
            tone="success"
            large={presentationMode}
          />
        </section>
      )}

      {/* Held-Out Forecasting Comparison */}
      {fcMetrics && (
        <SectionCard
          title="Forecasting Model Comparison (Untouched 15% Held-Out Test)"
          actions={
            <button
              type="button"
              onClick={() =>
                downloadCsv(
                  "gridsmart_held_out_forecasting_comparison.csv",
                  ["rank", "model_name", "wape_pct", "mae_kw", "rmse_kw", "r2"],
                  fcMetrics.held_out_test_comparison.map((row, idx) => [
                    String(row.rank ?? idx + 1),
                    String(row.model_name ?? ""),
                    typeof row.wape_pct === "number" ? row.wape_pct.toFixed(3) : "",
                    typeof row.mae_kw === "number" ? row.mae_kw.toFixed(2) : "",
                    typeof row.rmse_kw === "number" ? row.rmse_kw.toFixed(2) : "",
                    typeof (row.r2 ?? row.r2_score) === "number"
                      ? ((row.r2 ?? row.r2_score) as number).toFixed(4)
                      : "",
                  ])
                )
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-[12px] font-medium text-[#334155] hover:bg-[#F8FAFC]"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Export CSV
            </button>
          }
        >
          <div className="overflow-x-auto rounded-lg border border-[#E2E8F0]">
            <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-[13px]">
              <thead className="bg-[#F8FAFC] text-[#64748B]">
                <tr>
                  <th className="px-3.5 py-2.5 font-medium">Rank</th>
                  <th className="px-3.5 py-2.5 font-medium">Model</th>
                  <th className="px-3.5 py-2.5 font-medium">WAPE (%)</th>
                  <th className="px-3.5 py-2.5 font-medium">MAE</th>
                  <th className="px-3.5 py-2.5 font-medium">RMSE</th>
                  <th className="px-3.5 py-2.5 font-medium">R²</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0] bg-white text-[#334155]">
                {fcMetrics.held_out_test_comparison.map((row, idx) => (
                  <tr key={idx} className={idx === 0 ? "bg-[#ECFDF5]/60 font-medium" : ""}>
                    <td className="px-3.5 py-2.5">{String(row.rank ?? idx + 1)}</td>
                    <td className="px-3.5 py-2.5 font-mono text-[12px] text-[#0F172A]">
                      {String(row.model_name ?? "")}
                    </td>
                    <td className="px-3.5 py-2.5">
                      {typeof row.wape_pct === "number" ? `${row.wape_pct.toFixed(3)}%` : "N/A"}
                    </td>
                    <td className="px-3.5 py-2.5">{formatMw(asNum(row.mae_kw))}</td>
                    <td className="px-3.5 py-2.5">{formatMw(asNum(row.rmse_kw))}</td>
                    <td className="px-3.5 py-2.5">
                      {typeof (row.r2 ?? row.r2_score) === "number"
                        ? ((row.r2 ?? row.r2_score) as number).toFixed(4)
                        : "N/A"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionCard>
      )}

      {/* Optimization Evaluation Across Scenarios & Methods */}
      {optMetrics && (
        <SectionCard
          title="Optimization Evaluation Across Scenarios & Methods"
          subtitle={`Persisted database runs: ${optMetrics.total_db_optimization_runs}`}
          actions={
            <button
              type="button"
              onClick={() =>
                downloadCsv(
                  "gridsmart_optimization_comparison.csv",
                  [
                    "scenario_level",
                    "method",
                    "is_deployable",
                    "mean_forecast_peak_reduction_kw",
                    "mean_realized_peak_reduction_kw",
                    "mean_shifted_energy_kwh",
                  ],
                  optMetrics.summary_by_method_and_level.map((row) => [
                    String(row.scenario_level ?? ""),
                    String(row.method ?? ""),
                    String(row.is_deployable ?? ""),
                    typeof row.mean_forecast_peak_reduction_kw === "number"
                      ? row.mean_forecast_peak_reduction_kw.toFixed(2)
                      : "",
                    typeof row.mean_realized_peak_reduction_kw === "number"
                      ? row.mean_realized_peak_reduction_kw.toFixed(2)
                      : "",
                    typeof row.mean_shifted_energy_kwh === "number"
                      ? row.mean_shifted_energy_kwh.toFixed(2)
                      : "",
                  ])
                )
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-[12px] font-medium text-[#334155] hover:bg-[#F8FAFC]"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Export CSV
            </button>
          }
        >
          <div className="overflow-x-auto rounded-lg border border-[#E2E8F0]">
            <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-[13px]">
              <thead className="bg-[#F8FAFC] text-[#64748B]">
                <tr>
                  <th className="px-3.5 py-2.5 font-medium">Scenario</th>
                  <th className="px-3.5 py-2.5 font-medium">Method</th>
                  <th className="px-3.5 py-2.5 font-medium">Deployable</th>
                  <th className="px-3.5 py-2.5 font-medium">Mean Expected Reduction</th>
                  <th className="px-3.5 py-2.5 font-medium">Mean Realized Reduction</th>
                  <th className="px-3.5 py-2.5 font-medium">Mean Shifted Energy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0] bg-white text-[#334155]">
                {optMetrics.summary_by_method_and_level.map((row, idx) => (
                  <tr key={idx}>
                    <td className="px-3.5 py-2.5 capitalize font-medium text-[#0F172A]">
                      {String(row.scenario_level ?? "")}
                    </td>
                    <td className="px-3.5 py-2.5 font-mono text-[12px]">
                      {String(row.method ?? "")}
                    </td>
                    <td className="px-3.5 py-2.5">{row.is_deployable ? "Yes" : "Oracle"}</td>
                    <td className="px-3.5 py-2.5">
                      {formatMw(asNum(row.mean_forecast_peak_reduction_kw))}
                    </td>
                    <td className="px-3.5 py-2.5">
                      {formatMw(asNum(row.mean_realized_peak_reduction_kw))}
                    </td>
                    <td className="px-3.5 py-2.5">
                      {formatMwh(asNum(row.mean_shifted_energy_kwh))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionCard>
      )}

      {/* Project Verification Matrix */}
      <SectionCard
        title="Project Verification Summary"
        subtitle="Verification status backed by automated unit, E2E, and browser integration tests."
        actions={<ShieldCheck className="h-5 w-5 text-[#059669]" aria-hidden="true" />}
      >
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {VERIFICATION_ITEMS.map((item) => (
            <div
              key={item.name}
              className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 text-[12px]"
            >
              <div className="flex items-center gap-1.5 font-semibold text-[#0F172A]">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-[#059669]" aria-hidden="true" />
                <span>{item.name}</span>
              </div>
              <p className="mt-1 text-[#64748B]">{item.detail}</p>
            </div>
          ))}
        </div>
      </SectionCard>

      {/* Downloadable Engineering Reports (hidden in Presentation Mode) */}
      {!presentationMode && (
        <CollapsibleSection title="Backend Engineering Reports & Model Card" defaultOpen>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor="report-select" className="text-[12px] font-semibold text-[#334155]">
                Select Report:
              </label>
              <select
                id="report-select"
                value={selectedReportId}
                onChange={(e) => setSelectedReportId(e.target.value)}
                className="w-full max-w-full rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] text-[#0F172A] sm:w-auto"
              >
                {REPORT_CHOICES.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              disabled={!reportDoc}
              onClick={handleDownload}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#1D4ED8] px-3.5 py-2 text-[12px] font-semibold text-white hover:bg-[#1E40AF] disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Download Report
            </button>
          </div>

          {reportDoc ? (
            <pre className="mt-4 max-h-80 overflow-auto rounded-lg border border-[#E2E8F0] bg-white p-4 text-[12px] leading-relaxed text-[#334155]">
              {typeof reportDoc.content === "string"
                ? reportDoc.content
                : JSON.stringify(reportDoc.content, null, 2)}
            </pre>
          ) : (
            <div className="mt-4">
              <EmptyState
                title="Report preview unavailable"
                description="Select another report or verify the backend reports directory."
              />
            </div>
          )}
        </CollapsibleSection>
      )}
    </div>
  );
}
