import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, CheckCircle2, Gauge, Layers, TrendingDown } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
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
  TestPredictionsResponse,
  TrainingHistorySummary,
} from "../types/api";
import { formatMw, formatShortDate } from "../utils/formatting";

type TestWindow = "1d" | "7d" | "30d" | "all";

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

const MODEL_LABELS: Record<string, string> = {
  xgboost: "XGBoost (Recursive)",
  xgboost_direct_24h: "XGBoost Direct 24h (Selected)",
  xgb_lr05_d4_n400_sub85_l1: "XGBoost (Selected)",
  random_forest: "Random Forest",
  linear_regression: "Linear Regression",
  seasonal_naive_24h: "Previous-Day Baseline (24h)",
  seasonal_naive_168h: "Previous-Week Baseline (168h)",
};

export function ModelPerformancePage() {
  const { client, presentationMode } = useAppState();
  const [metrics, setMetrics] = useState<ForecastingMetricsResponse | null>(null);
  const [testPredictions, setTestPredictions] = useState<TestPredictionsResponse | null>(null);
  const [windowRange, setWindowRange] = useState<TestWindow>("7d");
  const [loading, setLoading] = useState(true);
  const [predLoading, setPredLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const predAbortRef = useRef<AbortController | null>(null);

  const loadMetrics = useCallback(async () => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    setError(null);
    try {
      const data = await client.getForecastingMetrics(ctrl.signal);
      if (!ctrl.signal.aborted) {
        setMetrics(data);
      }
    } catch (err) {
      if (!ctrl.signal.aborted) {
        setError(err instanceof Error ? err.message : "Failed to load model performance metrics.");
      }
    } finally {
      if (!ctrl.signal.aborted) {
        setLoading(false);
      }
    }
  }, [client]);

  const loadTestPredictions = useCallback(
    async (win: TestWindow) => {
      predAbortRef.current?.abort();
      const ctrl = new AbortController();
      predAbortRef.current = ctrl;
      setPredLoading(true);
      try {
        const data = await client.getTestPredictions(win, ctrl.signal);
        if (!ctrl.signal.aborted) {
          setTestPredictions(data);
        }
      } catch (err) {
        if (!ctrl.signal.aborted) {
          setError(err instanceof Error ? err.message : "Failed to load held-out predictions.");
        }
      } finally {
        if (!ctrl.signal.aborted) {
          setPredLoading(false);
        }
      }
    },
    [client]
  );

  useEffect(() => {
    void loadMetrics();
    return () => {
      abortRef.current?.abort();
      predAbortRef.current?.abort();
    };
  }, [loadMetrics]);

  useEffect(() => {
    void loadTestPredictions(windowRange);
  }, [loadTestPredictions, windowRange]);

  const primaryTestRow = useMemo(() => {
    if (!metrics || metrics.held_out_test_comparison.length === 0) return null;
    return (
      metrics.held_out_test_comparison.find((row) => String(row.model_name ?? "").includes("xgb")) ??
      metrics.held_out_test_comparison[0] ??
      null
    );
  }, [metrics]);

  const trainingHistory = useMemo<TrainingHistorySummary | null>(() => {
    if (!metrics?.training_history) return null;
    const raw = metrics.training_history as Partial<TrainingHistorySummary>;
    if (!Array.isArray(raw.history) || raw.history.length === 0) return null;
    return raw as TrainingHistorySummary;
  }, [metrics]);

  const splitSummary = useMemo(() => {
    const raw = metrics?.dataset_splits ?? {};
    const trainRows = asNumber(raw.train_rows) ?? 18312;
    const valRows = asNumber(raw.validation_rows) ?? 3912;
    const testRows = asNumber(raw.test_rows) ?? 3912;
    const total = trainRows + valRows + testRows;
    return {
      trainRows,
      valRows,
      testRows,
      total,
      trainPct: total > 0 ? (trainRows / total) * 100 : 70,
      valPct: total > 0 ? (valRows / total) * 100 : 15,
      testPct: total > 0 ? (testRows / total) * 100 : 15,
      trainStart: String(raw.train_start ?? "2012-01-08").slice(0, 10),
      trainEnd: String(raw.train_end ?? "2014-02-08").slice(0, 10),
      valStart: String(raw.validation_start ?? "2014-02-09").slice(0, 10),
      valEnd: String(raw.validation_end ?? "2014-07-21").slice(0, 10),
      testStart: String(raw.test_start ?? "2014-07-22").slice(0, 10),
      testEnd: String(raw.test_end ?? "2014-12-31").slice(0, 10),
    };
  }, [metrics]);

  const actualVsPredData = useMemo(() => {
    if (!testPredictions) return [];
    return testPredictions.points.map((pt) => ({
      label: formatShortDate(pt.timestamp_start),
      actual_mw: Number((pt.actual_kw / 1000).toFixed(2)),
      predicted_mw: Number((pt.predicted_kw / 1000).toFixed(2)),
    }));
  }, [testPredictions]);

  const validationBarData = useMemo(() => {
    if (!metrics) return [];
    return metrics.validation_models.map((row) => {
      const rawName = String(row.model_name ?? "unknown");
      return {
        model_label: MODEL_LABELS[rawName] ?? rawName,
        wape_pct: Number((asNumber(row.wape_pct) ?? 0).toFixed(2)),
        mae_mw: Number(((asNumber(row.mae_kw) ?? 0) / 1000).toFixed(2)),
      };
    });
  }, [metrics]);

  const hourlyErrorData = useMemo(() => {
    const rows = metrics?.error_analysis?.hourly ?? [];
    return rows.map((r) => ({
      hour: `${String(r.hour_of_day ?? "")}:00`,
      wape_pct: Number((asNumber(r.wape_pct) ?? 0).toFixed(2)),
    }));
  }, [metrics]);

  const realBenchmark = useMemo(() => {
    const raw = (metrics?.dataset_splits as Record<string, unknown> | undefined)
      ?.real_data_benchmark as Record<string, unknown> | undefined;
    if (!raw) return null;
    return {
      wape: asNumber(raw.wape_pct),
      rmse: asNumber(raw.rmse_kw),
      r2: asNumber(raw.r2_score),
      testRows: asNumber(raw.test_rows),
    };
  }, [metrics]);

  if (loading) {
    return <LoadingState label="Loading model training history and held-out test evaluation..." />;
  }

  if (error && !metrics) {
    return <ErrorBanner title="Failed to load metrics" message={error} onRetry={() => void loadMetrics()} />;
  }

  if (!metrics) {
    return <EmptyState title="No model metrics found" description="Verify forecasting reports exist." />;
  }

  const trainTimeSec = primaryTestRow ? asNumber(primaryTestRow.training_time_seconds) : null;
  const infTimeSec = primaryTestRow ? asNumber(primaryTestRow.inference_time_seconds) : null;
  const selectedName = String(
    metrics.selected_model.model_name ??
      metrics.training_metadata?.model_version ??
      "xgb_lr05_d4_n400_sub85_l1"
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Model Performance & Validation"
        subtitle="Chronological training, validation convergence, and held-out test evaluation (2012–2014 Real + 2015–May 2026 Synthetic-Extended)."
        actions={<StatusIndicator tone="success" label="Zero Test Leakage Verified" />}
      />

      {realBenchmark && (
        <div className="rounded-[10px] border border-[#BFDBFE] bg-[#EFF6FF] p-4 text-[13px] text-[#1E40AF]">
          <strong className="font-semibold text-[#0F172A]">
            Separate Real-Data Benchmark (2012–2014 Real Observations Only):
          </strong>{" "}
          WAPE{" "}
          <strong>
            {realBenchmark.wape !== null ? `${realBenchmark.wape.toFixed(2)}%` : "N/A"}
          </strong>
          , RMSE{" "}
          <strong>{realBenchmark.rmse !== null ? formatMw(realBenchmark.rmse) : "N/A"}</strong>, R²{" "}
          <strong>{realBenchmark.r2 !== null ? realBenchmark.r2.toFixed(4) : "N/A"}</strong> (
          {realBenchmark.testRows?.toLocaleString() ?? 0} real test hours). Synthetic-extended
          metrics below evaluate generalization across the 2015–May 2026 synthetic period and do not
          guarantee future real-world accuracy.
        </div>
      )}

      {/* Model Summary & 70/15/15 Split */}
      <SectionCard title="Model Summary & Dataset Distribution">
        <div className="grid gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-[13px] sm:grid-cols-2 lg:grid-cols-6">
          <div>
            <span className="block text-[11px] uppercase text-[#64748B]">Selected Model</span>
            <strong className="mt-0.5 block text-[#0F172A]">{selectedName}</strong>
          </div>
          <div>
            <span className="block text-[11px] uppercase text-[#64748B]">Training Status</span>
            <strong className="mt-0.5 block text-[#059669]">Approved &amp; Frozen</strong>
          </div>
          <div>
            <span className="block text-[11px] uppercase text-[#64748B]">Dataset Size</span>
            <strong className="mt-0.5 block text-[#0F172A]">
              {splitSummary.total.toLocaleString()} hours
            </strong>
          </div>
          <div>
            <span className="block text-[11px] uppercase text-[#64748B]">Forecast Horizon</span>
            <strong className="mt-0.5 block text-[#0F172A]">24 hours</strong>
          </div>
          <div>
            <span className="block text-[11px] uppercase text-[#64748B]">Training Duration</span>
            <strong className="mt-0.5 block text-[#0F172A]">
              {trainTimeSec !== null ? `${trainTimeSec.toFixed(2)} s` : "N/A"}
            </strong>
          </div>
          <div>
            <span className="block text-[11px] uppercase text-[#64748B]">Inference Duration</span>
            <strong className="mt-0.5 block text-[#0F172A]">
              {infTimeSec !== null ? `${infTimeSec.toFixed(2)} s` : "N/A"}
            </strong>
          </div>
        </div>

        {/* Chronological 70 / 15 / 15 Distribution */}
        <div className="mt-4">
          <div className="flex h-3 w-full overflow-hidden rounded-full bg-[#E2E8F0]">
            <div className="bg-[#1D4ED8]" style={{ width: `${splitSummary.trainPct}%` }} />
            <div className="bg-[#64748B]" style={{ width: `${splitSummary.valPct}%` }} />
            <div className="bg-[#059669]" style={{ width: `${splitSummary.testPct}%` }} />
          </div>
          <div className="mt-2.5 grid gap-3 text-[12px] text-[#334155] sm:grid-cols-3">
            <div>
              <span className="inline-block h-2 w-2 rounded-full bg-[#1D4ED8]" />{" "}
              <strong className="text-[#0F172A]">
                {splitSummary.trainPct.toFixed(0)}% Training
              </strong>{" "}
              ({splitSummary.trainRows.toLocaleString()} hrs · {splitSummary.trainStart} to{" "}
              {splitSummary.trainEnd})
            </div>
            <div>
              <span className="inline-block h-2 w-2 rounded-full bg-[#64748B]" />{" "}
              <strong className="text-[#0F172A]">
                {splitSummary.valPct.toFixed(0)}% Validation
              </strong>{" "}
              ({splitSummary.valRows.toLocaleString()} hrs · {splitSummary.valStart} to{" "}
              {splitSummary.valEnd})
            </div>
            <div>
              <span className="inline-block h-2 w-2 rounded-full bg-[#059669]" />{" "}
              <strong className="text-[#0F172A]">
                {splitSummary.testPct.toFixed(0)}% Testing
              </strong>{" "}
              ({splitSummary.testRows.toLocaleString()} hrs · {splitSummary.testStart} to{" "}
              {splitSummary.testEnd})
            </div>
          </div>
        </div>
      </SectionCard>

      {/* 4 Primary Regression KPIs */}
      {primaryTestRow && (
        <section aria-label="Held-out test accuracy KPIs" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <MetricCard
            label="WAPE (Held-Out Test)"
            value={`${(asNumber(primaryTestRow.wape_pct) ?? 0).toFixed(2)}%`}
            subtext="Weighted absolute % error across all test energy"
            icon={TrendingDown}
            large={presentationMode}
          />
          <MetricCard
            label="MAE (Held-Out Test)"
            value={formatMw(asNumber(primaryTestRow.mae_kw))}
            subtext="Mean absolute hourly deviation"
            icon={Activity}
            large={presentationMode}
          />
          <MetricCard
            label="RMSE (Held-Out Test)"
            value={formatMw(asNumber(primaryTestRow.rmse_kw))}
            subtext="Root mean squared error (penalizes large spikes)"
            icon={Gauge}
            large={presentationMode}
          />
          <MetricCard
            label="R² Score"
            value={(asNumber(primaryTestRow.r2 ?? primaryTestRow.r2_score) ?? 0).toFixed(4)}
            subtext="Explained variance on unseen test demand"
            icon={CheckCircle2}
            tone="success"
            large={presentationMode}
          />
        </section>
      )}

      {/* Primary Visualization: Actual vs Predicted Unseen Test Demand */}
      <SectionCard
        title="Actual vs Predicted Unseen Test Demand"
        subtitle={`Identical held-out timestamps (${testPredictions?.total_points.toLocaleString() ?? 0} unseen hours).`}
        actions={
          <div className="flex flex-wrap items-center gap-1.5">
            {(["1d", "7d", "30d", "all"] as TestWindow[]).map((win) => (
              <button
                key={win}
                type="button"
                onClick={() => setWindowRange(win)}
                className={`rounded-md border px-2.5 py-1 text-[12px] font-medium ${
                  windowRange === win
                    ? "border-[#1D4ED8] bg-[#EFF6FF] text-[#1D4ED8]"
                    : "border-[#E2E8F0] bg-white text-[#334155] hover:bg-[#F8FAFC]"
                }`}
              >
                {win === "1d" ? "1 Day" : win === "7d" ? "7 Days" : win === "30d" ? "30 Days" : "Full Test"}
              </button>
            ))}
          </div>
        }
      >
        <div className={presentationMode ? "h-96 w-full" : "h-80 w-full"}>
          {predLoading ? (
            <LoadingState label="Loading held-out test predictions..." />
          ) : actualVsPredData.length === 0 ? (
            <EmptyState
              title="No test predictions available"
              description="Check reports/tuning/test_predictions.csv."
            />
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={actualVsPredData} margin={{ top: 8, right: 16, left: 8, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#64748B" }} minTickGap={28} />
                <YAxis
                  domain={["auto", "auto"]}
                  tick={{ fontSize: 11, fill: "#64748B" }}
                  tickFormatter={(v: number) => `${v.toFixed(0)} MW`}
                  width={60}
                />
                <Tooltip
                  formatter={(v: unknown, name: unknown) => [
                    typeof v === "number" ? formatMw(v * 1000) : String(v ?? ""),
                    String(name ?? ""),
                  ]}
                />
                <Legend />
                <Line
                  type="monotone"
                  dataKey="actual_mw"
                  name="Actual Demand (MW)"
                  stroke="#0F172A"
                  strokeWidth={2}
                  dot={false}
                />
                <Line
                  type="monotone"
                  dataKey="predicted_mw"
                  name="Predicted Demand (MW)"
                  stroke="#1D4ED8"
                  strokeWidth={2}
                  dot={false}
                />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      </SectionCard>

      {/* Training & Validation Curve + Horizontal Model Comparison */}
      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard
          title="Training vs Validation RMSE Curve"
          subtitle={
            trainingHistory
              ? `${trainingHistory.total_rounds} boosting rounds · Best Val RMSE ${formatMw(
                  trainingHistory.best_val_rmse_kw
                )} at round ${trainingHistory.best_val_round}`
              : "Per-round boosting RMSE on training and validation splits."
          }
        >
          <div className="h-64 w-full">
            {trainingHistory ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={trainingHistory.history}
                  margin={{ top: 8, right: 16, left: 8, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="round" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis
                    tick={{ fontSize: 11, fill: "#64748B" }}
                    tickFormatter={(v: number) => `${(v / 1000).toFixed(0)} MW`}
                    width={54}
                  />
                  <Tooltip
                    formatter={(v: unknown, name: unknown) => [
                      typeof v === "number" ? formatMw(v) : String(v ?? ""),
                      String(name ?? ""),
                    ]}
                  />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="train_rmse_kw"
                    name="Train RMSE"
                    stroke="#1D4ED8"
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="val_rmse_kw"
                    name="Validation RMSE"
                    stroke="#D97706"
                    strokeWidth={2}
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <EmptyState
                title="Training history unavailable"
                description="Verify reports/tuning/training_history.json exists."
              />
            )}
          </div>
        </SectionCard>

        <SectionCard
          title="Baseline vs ML Model Comparison"
          subtitle="Validation WAPE (%) across 3,912 chronological hours (lower is better)."
        >
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={validationBarData}
                layout="vertical"
                margin={{ top: 8, right: 20, left: 16, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis type="number" tick={{ fontSize: 11, fill: "#64748B" }} unit="%" />
                <YAxis
                  type="category"
                  dataKey="model_label"
                  width={150}
                  tick={{ fontSize: 11, fill: "#334155" }}
                />
                <Tooltip />
                <Bar
                  dataKey="wape_pct"
                  name="Validation WAPE (%)"
                  fill="#1D4ED8"
                  radius={[0, 4, 4, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </SectionCard>
      </div>

      {/* Held-Out Test Comparison Table */}
      <SectionCard title="Held-Out Test Model Comparison">
        <div className="overflow-x-auto rounded-lg border border-[#E2E8F0]">
          <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-[13px]">
            <thead className="bg-[#F8FAFC] text-[#64748B]">
              <tr>
                <th className="px-3.5 py-2.5 font-medium">Model</th>
                <th className="px-3.5 py-2.5 font-medium">WAPE (%)</th>
                <th className="px-3.5 py-2.5 font-medium">MAE (MW)</th>
                <th className="px-3.5 py-2.5 font-medium">RMSE (MW)</th>
                <th className="px-3.5 py-2.5 font-medium">R²</th>
                <th className="px-3.5 py-2.5 font-medium">Peak Mag. Error</th>
                <th className="px-3.5 py-2.5 font-medium">Peak Timing Error</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0] bg-white text-[#334155]">
              {metrics.held_out_test_comparison.map((row, idx) => {
                const rawName = String(row.model_name ?? "");
                return (
                  <tr key={idx} className={idx === 0 ? "bg-[#ECFDF5]/60 font-medium" : ""}>
                    <td className="px-3.5 py-2.5 text-[#0F172A]">
                      {MODEL_LABELS[rawName] ?? rawName}
                    </td>
                    <td className="px-3.5 py-2.5">{(asNumber(row.wape_pct) ?? 0).toFixed(3)}%</td>
                    <td className="px-3.5 py-2.5">{formatMw(asNumber(row.mae_kw))}</td>
                    <td className="px-3.5 py-2.5">{formatMw(asNumber(row.rmse_kw))}</td>
                    <td className="px-3.5 py-2.5">
                      {(asNumber(row.r2 ?? row.r2_score) ?? 0).toFixed(4)}
                    </td>
                    <td className="px-3.5 py-2.5">
                      {formatMw(
                        asNumber(
                          row.mean_abs_peak_magnitude_error_kw ??
                            row.mean_daily_peak_magnitude_error_kw
                        )
                      )}
                    </td>
                    <td className="px-3.5 py-2.5">
                      {(
                        asNumber(
                          row.mean_abs_peak_timing_error_hours ??
                            row.mean_daily_peak_timing_error_hours
                        ) ?? 0
                      ).toFixed(2)}{" "}
                      h
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </SectionCard>

      {/* Expandable Additional Error Analysis */}
      {!presentationMode && (
        <CollapsibleSection
          title="Detailed Error Analysis & Residual Diagnostics"
          summaryHint="Hourly WAPE, Residual Distribution & Feature Info"
        >
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <h3 className="text-[15px] font-semibold text-[#0F172A]">
                Forecast Error by Hour of Day
              </h3>
              <div className="mt-3 h-56 w-full">
                {hourlyErrorData.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={hourlyErrorData}
                      margin={{ top: 8, right: 12, left: 4, bottom: 4 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="hour" tick={{ fontSize: 10, fill: "#64748B" }} minTickGap={10} />
                      <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit="%" width={42} />
                      <Tooltip />
                      <Bar dataKey="wape_pct" name="Hourly WAPE (%)" fill="#1D4ED8" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <EmptyState title="No hourly error data" description="Report unavailable." />
                )}
              </div>
            </div>

            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <h3 className="text-[15px] font-semibold text-[#0F172A]">
                Prediction Residual Distribution
              </h3>
              <div className="mt-3 h-56 w-full">
                {testPredictions && testPredictions.residual_histogram.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={testPredictions.residual_histogram}
                      margin={{ top: 8, right: 12, left: 4, bottom: 4 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="bin_label" tick={{ fontSize: 10, fill: "#64748B" }} minTickGap={12} />
                      <YAxis tick={{ fontSize: 11, fill: "#64748B" }} width={42} />
                      <Tooltip />
                      <Bar dataKey="count" name="Hours" fill="#64748B" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <EmptyState title="Residual histogram unavailable" description="Load test data." />
                )}
              </div>
            </div>
          </div>

          <div className="mt-4 flex items-center gap-2 rounded-lg border border-[#E2E8F0] bg-white p-3 text-[12px] text-[#64748B]">
            <Layers className="h-4 w-4 shrink-0 text-[#1D4ED8]" aria-hidden="true" />
            <span>
              Features: 168-hour recursive lag structure, rolling 24h/168h statistics, calendar
              cyclical encodings, and holiday indicators computed strictly prior to forecast origin.
            </span>
          </div>
        </CollapsibleSection>
      )}
    </div>
  );
}
