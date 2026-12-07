import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, ArrowRight, Calendar, Clock, Download, Play, Zap } from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceDot,
  ReferenceLine,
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
import type { HistoryPoint } from "../types/api";
import {
  downloadCsv,
  formatKw,
  formatMw,
  formatMwh,
  formatShortDate,
  formatShortHour,
  riskLabelText,
} from "../utils/formatting";

type HistoryRange = "24h" | "7d" | "30d" | "custom";

const REPLAY_PRESETS = [
  { label: "Forecast June 1, 2026 (Beyond Dataset)", date: "2026-06-01" },
  { label: "Recent Synthetic Replay (2026-05-15)", date: "2026-05-15" },
  { label: "2025 Summer Replay (2025-07-15)", date: "2025-07-15" },
  { label: "Original Real Data (2014-07-24)", date: "2014-07-24" },
];

export function DemandForecastingPage({
  onNavigate,
}: {
  onNavigate: (tab: string) => void;
}) {
  const {
    client,
    activeDataset,
    activeForecast,
    activePeakAnalysis,
    bootLoading,
    bootError,
    presentationMode,
    refreshBoot,
    setActiveForecastClean,
    setActivePeakAnalysis,
  } = useAppState();

  const [replayDate, setReplayDate] = useState<string>("2026-05-15");
  const [forecastLoading, setForecastLoading] = useState(false);
  const [forecastError, setForecastError] = useState<string | null>(null);

  const [historyRange, setHistoryRange] = useState<HistoryRange>("7d");
  const [customStartDate, setCustomStartDate] = useState<string>("2026-05-08");
  const [customEndDate, setCustomEndDate] = useState<string>("2026-05-15");
  const [historyPoints, setHistoryPoints] = useState<HistoryPoint[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [replayActualPoints, setReplayActualPoints] = useState<HistoryPoint[]>([]);

  const forecastAbortRef = useRef<AbortController | null>(null);
  const historyAbortRef = useRef<AbortController | null>(null);
  const replayActualAbortRef = useRef<AbortController | null>(null);
  const autoTriggeredRef = useRef(false);

  const runForecast = useCallback(
    async (dateStr: string) => {
      if (!activeDataset) return;
      forecastAbortRef.current?.abort();
      const ctrl = new AbortController();
      forecastAbortRef.current = ctrl;

      setForecastLoading(true);
      setForecastError(null);
      try {
        const forecast = await client.createForecast(
          {
            forecast_origin: `${dateStr}T00:00:00`,
            dataset_id: activeDataset.dataset_id,
            execution_mode: dateStr >= "2026-06-01" ? "scheduled_forecast" : "historical_replay",
          },
          ctrl.signal
        );
        if (ctrl.signal.aborted) return;
        setActiveForecastClean(forecast);
        try {
          const peaks = await client.getForecastPeaks(forecast.run_id, null, ctrl.signal);
          if (!ctrl.signal.aborted) {
            setActivePeakAnalysis(peaks);
          }
        } catch {
          // Non-fatal: forecast still displays
        }
      } catch (err) {
        if (!ctrl.signal.aborted) {
          setForecastError(
            err instanceof Error ? err.message : "Failed to generate 24-hour forecast."
          );
        }
      } finally {
        if (!ctrl.signal.aborted) {
          setForecastLoading(false);
        }
      }
    },
    [activeDataset, client, setActiveForecastClean, setActivePeakAnalysis]
  );

  useEffect(() => {
    if (activeDataset && !activeForecast && !autoTriggeredRef.current) {
      autoTriggeredRef.current = true;
      void runForecast(replayDate);
    }
  }, [activeDataset, activeForecast, replayDate, runForecast]);

  useEffect(() => {
    if (!activeDataset) return;
    historyAbortRef.current?.abort();
    const ctrl = new AbortController();
    historyAbortRef.current = ctrl;

    const loadHistory = async () => {
      setHistoryLoading(true);
      setHistoryError(null);
      try {
        const anchorMs = Date.parse(`${replayDate}T00:00:00Z`);
        let startIso: string;
        let endIso: string;
        let limit = 200;

        if (historyRange === "24h") {
          startIso = new Date(anchorMs - 24 * 3600 * 1000).toISOString().slice(0, 19);
          endIso = new Date(anchorMs).toISOString().slice(0, 19);
          limit = 48;
        } else if (historyRange === "7d") {
          startIso = new Date(anchorMs - 7 * 24 * 3600 * 1000).toISOString().slice(0, 19);
          endIso = new Date(anchorMs).toISOString().slice(0, 19);
          limit = 200;
        } else if (historyRange === "30d") {
          startIso = new Date(anchorMs - 30 * 24 * 3600 * 1000).toISOString().slice(0, 19);
          endIso = new Date(anchorMs).toISOString().slice(0, 19);
          limit = 750;
        } else {
          startIso = `${customStartDate}T00:00:00`;
          endIso = `${customEndDate}T23:00:00`;
          limit = 1000;
        }

        const res = await client.getHistory(
          {
            dataset_id: activeDataset.dataset_id,
            start_timestamp: startIso,
            end_timestamp: endIso,
            limit,
          },
          ctrl.signal
        );
        if (!ctrl.signal.aborted) {
          setHistoryPoints(res.items);
        }
      } catch (err) {
        if (!ctrl.signal.aborted) {
          setHistoryError(
            err instanceof Error ? err.message : "Failed to load historical electricity demand."
          );
        }
      } finally {
        if (!ctrl.signal.aborted) {
          setHistoryLoading(false);
        }
      }
    };

    void loadHistory();
    return () => ctrl.abort();
  }, [activeDataset, client, customEndDate, customStartDate, historyRange, replayDate]);

  useEffect(() => {
    if (!activeDataset || !activeForecast) {
      setReplayActualPoints([]);
      return;
    }
    replayActualAbortRef.current?.abort();
    const ctrl = new AbortController();
    replayActualAbortRef.current = ctrl;

    const originDate = activeForecast.forecast_origin.slice(0, 10);
    client
      .getHistory(
        {
          dataset_id: activeDataset.dataset_id,
          start_timestamp: `${originDate}T00:00:00`,
          end_timestamp: `${originDate}T23:00:00`,
          limit: 24,
        },
        ctrl.signal
      )
      .then((res) => {
        if (!ctrl.signal.aborted) {
          setReplayActualPoints(res.items);
        }
      })
      .catch(() => {
        if (!ctrl.signal.aborted) {
          setReplayActualPoints([]);
        }
      });

    return () => ctrl.abort();
  }, [activeDataset, activeForecast, client]);

  useEffect(() => {
    return () => {
      forecastAbortRef.current?.abort();
      historyAbortRef.current?.abort();
      replayActualAbortRef.current?.abort();
    };
  }, []);

  const forecastStats = useMemo(() => {
    if (!activeForecast || activeForecast.predictions.length === 0) return null;
    const preds = activeForecast.predictions;
    let peak = preds[0]!;
    let sum = 0;
    for (const p of preds) {
      sum += p.predicted_kw;
      if (p.predicted_kw > peak.predicted_kw) peak = p;
    }
    const avgKw = sum / preds.length;
    const loadFactorPct = peak.predicted_kw > 0 ? (avgKw / peak.predicted_kw) * 100 : 0;
    return {
      peakKw: peak.predicted_kw,
      peakTime: formatShortHour(peak.timestamp_start),
      peakTimestamp: peak.timestamp_start,
      avgKw,
      totalKwh: activeForecast.summary_total_kwh,
      loadFactorPct,
    };
  }, [activeForecast]);

  const riskByStep = useMemo(() => {
    const map = new Map<number, { risk: string; utilPct: number | null }>();
    if (activePeakAnalysis) {
      for (const h of activePeakAnalysis.hourly_assessments) {
        map.set(h.horizon_step, {
          risk: riskLabelText(h.risk_level),
          utilPct: h.utilization_pct,
        });
      }
    }
    return map;
  }, [activePeakAnalysis]);

  const actualByHourKey = useMemo(() => {
    const map = new Map<string, number>();
    for (const pt of replayActualPoints) {
      map.set(pt.timestamp_start.slice(0, 13), pt.avg_power_kw);
    }
    return map;
  }, [replayActualPoints]);

  const forecastChartData = useMemo(() => {
    if (!activeForecast) return [];
    return activeForecast.predictions.map((p) => {
      const actualKw = actualByHourKey.get(p.timestamp_start.slice(0, 13));
      const predMw = Number((p.predicted_kw / 1000).toFixed(2));
      const actualMw = actualKw !== undefined ? Number((actualKw / 1000).toFixed(2)) : undefined;
      const lowerMw =
        p.lower_bound_kw !== null ? Number((p.lower_bound_kw / 1000).toFixed(2)) : undefined;
      const upperMw =
        p.upper_bound_kw !== null ? Number((p.upper_bound_kw / 1000).toFixed(2)) : undefined;
      return {
        hourLabel: formatShortHour(p.timestamp_start),
        timestamp: p.timestamp_start,
        predicted_kw: Number(p.predicted_kw.toFixed(1)),
        predicted_mw: predMw,
        actual_kw: actualKw !== undefined ? Number(actualKw.toFixed(1)) : undefined,
        actual_mw: actualMw,
        confidence_band_mw:
          lowerMw !== undefined && upperMw !== undefined
            ? ([lowerMw, upperMw] as [number, number])
            : undefined,
      };
    });
  }, [activeForecast, actualByHourKey]);

  const replayAccuracy = useMemo(() => {
    if (!activeForecast || forecastChartData.length === 0) return null;
    const matched = forecastChartData.filter((d) => d.actual_kw !== undefined);
    if (matched.length === 0) return null;
    let sumActual = 0;
    let sumAbsErr = 0;
    let maxActual = 0;
    for (const d of matched) {
      const act = d.actual_kw!;
      sumActual += act;
      sumAbsErr += Math.abs(act - d.predicted_kw);
      if (act > maxActual) maxActual = act;
    }
    return {
      matchedHours: matched.length,
      wapePct: sumActual > 0 ? (sumAbsErr / sumActual) * 100 : 0,
      maeKw: sumAbsErr / matched.length,
      actualPeakKw: maxActual,
    };
  }, [activeForecast, forecastChartData]);

  const historyChartData = useMemo(() => {
    return historyPoints.map((pt) => ({
      label:
        historyRange === "24h"
          ? formatShortHour(pt.timestamp_start)
          : formatShortDate(pt.timestamp_start),
      timestamp: pt.timestamp_start,
      avg_power_mw: Number((pt.avg_power_kw / 1000).toFixed(2)),
    }));
  }, [historyPoints, historyRange]);

  const historySummary = useMemo(() => {
    if (historyPoints.length === 0) return null;
    let peak = 0;
    let sum = 0;
    for (const pt of historyPoints) {
      sum += pt.avg_power_kw;
      if (pt.avg_power_kw > peak) peak = pt.avg_power_kw;
    }
    return { avgKw: sum / historyPoints.length, peakKw: peak, count: historyPoints.length };
  }, [historyPoints]);

  if (bootLoading && !activeDataset) {
    return <LoadingState label="Connecting to GridSmart backend..." />;
  }

  if (bootError && !activeDataset) {
    return (
      <ErrorBanner
        title="Backend unavailable"
        message={bootError}
        onRetry={() => void refreshBoot()}
      />
    );
  }

  const handleDownloadForecastCsv = () => {
    if (!activeForecast) return;
    downloadCsv(
      `gridsmart_forecast_${activeForecast.forecast_origin.slice(0, 10)}.csv`,
      [
        "horizon_step",
        "timestamp_start",
        "predicted_kw",
        "actual_kw",
        "utilization_pct",
        "risk_level",
      ],
      activeForecast.predictions.map((p) => {
        const act = actualByHourKey.get(p.timestamp_start.slice(0, 13));
        const riskEntry = riskByStep.get(p.horizon_step);
        return [
          p.horizon_step,
          p.timestamp_start,
          p.predicted_kw.toFixed(2),
          act !== undefined ? act.toFixed(2) : "",
          riskEntry?.utilPct !== null && riskEntry?.utilPct !== undefined
            ? riskEntry.utilPct.toFixed(1)
            : "",
          riskEntry?.risk ?? "N/A",
        ];
      })
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Electricity Demand Forecasting"
        subtitle="Analyze historical electricity consumption and predict demand for the next 24 hours."
        actions={
          activeForecast && (
            <button
              type="button"
              onClick={() => onNavigate("optimization")}
              className="inline-flex items-center gap-2 rounded-lg border border-[#1D4ED8] bg-[#EFF6FF] px-4 py-2 text-[13px] font-semibold text-[#1D4ED8] transition-colors hover:bg-[#DBEAFE]"
            >
              <span>Optimize This Forecast</span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          )
        }
      />

      {/* Forecast Configuration */}
      <SectionCard ariaLabel="Forecast configuration">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label
                htmlFor="replay-date-input"
                className="block text-[12px] font-medium text-[#334155]"
              >
                Forecast Date (Historical Replay)
              </label>
              <div className="relative mt-1 flex items-center">
                <Calendar
                  className="pointer-events-none absolute left-3 h-4 w-4 text-[#64748B]"
                  aria-hidden="true"
                />
                <input
                  id="replay-date-input"
                  type="date"
                  min="2012-01-08"
                  max="2026-06-01"
                  value={replayDate}
                  onChange={(e) => setReplayDate(e.target.value)}
                  className="rounded-lg border border-[#E2E8F0] bg-white py-2 pl-9 pr-3 text-[14px] font-medium text-[#0F172A] focus:border-[#1D4ED8] focus:outline-none"
                />
              </div>
            </div>

            <button
              type="button"
              disabled={forecastLoading || !activeDataset}
              onClick={() => void runForecast(replayDate)}
              className="inline-flex items-center gap-2 rounded-lg bg-[#1D4ED8] px-4 py-2 text-[14px] font-medium text-white transition-colors hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              {forecastLoading ? "Predicting..." : "Predict Next 24 Hours"}
            </button>

            <StatusIndicator
              tone="neutral"
              label={
                replayDate >= "2026-06-01"
                  ? "Synthetic-Extended Forecast (Beyond Dataset)"
                  : replayDate >= "2015-01-01"
                  ? "Synthetic-Extended Replay (2015–2026)"
                  : "Real Historical Replay (2012–2014)"
              }
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {REPLAY_PRESETS.map((preset) => (
              <button
                key={preset.date}
                type="button"
                onClick={() => {
                  setReplayDate(preset.date);
                  void runForecast(preset.date);
                }}
                className={`rounded-md border px-2.5 py-1 text-[12px] font-medium transition-colors ${
                  replayDate === preset.date
                    ? "border-[#1D4ED8] bg-[#EFF6FF] text-[#1D4ED8]"
                    : "border-[#E2E8F0] bg-white text-[#334155] hover:bg-[#F8FAFC]"
                }`}
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>
      </SectionCard>

      {forecastError && (
        <ErrorBanner
          title="Forecast generation failed"
          message={forecastError}
          onRetry={() => void runForecast(replayDate)}
        />
      )}

      {forecastLoading && !activeForecast && (
        <LoadingState label="Running 24-hour XGBoost forecast..." />
      )}

      {/* 4 Primary KPI Cards */}
      {activeForecast && forecastStats && (
        <section aria-label="Forecast summary KPIs" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <MetricCard
            label="Predicted Peak Demand"
            value={formatMw(forecastStats.peakKw)}
            subtext={
              activePeakAnalysis
                ? `Grid risk: ${riskLabelText(activePeakAnalysis.overall_risk_level)}`
                : `${formatKw(forecastStats.peakKw, 0)}`
            }
            icon={Zap}
            large={presentationMode}
          />
          <MetricCard
            label="Expected Peak Time"
            value={`${forecastStats.peakTime} UTC`}
            subtext={`Date: ${activeForecast.forecast_origin.slice(0, 10)}`}
            icon={Clock}
            large={presentationMode}
          />
          <MetricCard
            label="Average Demand"
            value={formatMw(forecastStats.avgKw)}
            subtext={`Load factor: ${forecastStats.loadFactorPct.toFixed(1)}%`}
            icon={Activity}
            large={presentationMode}
          />
          <MetricCard
            label="Predicted Daily Energy"
            value={formatMwh(forecastStats.totalKwh)}
            subtext="24-hour cumulative forecast"
            icon={Calendar}
            large={presentationMode}
          />
        </section>
      )}

      {/* Primary Visualization: Next 24-Hour Predicted vs Actual Graph */}
      {activeForecast && forecastStats && (
        <SectionCard
          title={`Next 24-Hour Forecast vs Actual (${activeForecast.forecast_origin.slice(0, 10)})`}
          subtitle="Blue curve shows predicted hourly demand (MW); dark curve shows actual observed demand for the selected replay date; shaded band shows 90% prediction interval."
          actions={
            <button
              type="button"
              onClick={handleDownloadForecastCsv}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-[12px] font-medium text-[#334155] hover:bg-[#F8FAFC]"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Download CSV
            </button>
          }
        >
          {replayAccuracy && (
            <div className="mb-4 grid gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-[12px] sm:grid-cols-4">
              <div>
                <span className="block text-[#64748B]">Selected Day Accuracy (WAPE)</span>
                <strong className="text-[14px] text-[#0F172A]">
                  {replayAccuracy.wapePct.toFixed(2)}%
                </strong>
              </div>
              <div>
                <span className="block text-[#64748B]">Mean Hourly Error (MAE)</span>
                <strong className="text-[14px] text-[#0F172A]">
                  {formatMw(replayAccuracy.maeKw)}
                </strong>
              </div>
              <div>
                <span className="block text-[#64748B]">Actual Observed Peak</span>
                <strong className="text-[14px] text-[#0F172A]">
                  {formatMw(replayAccuracy.actualPeakKw)}
                </strong>
              </div>
              <div>
                <span className="block text-[#64748B]">Predicted Peak</span>
                <strong className="text-[14px] text-[#1D4ED8]">
                  {formatMw(forecastStats.peakKw)}
                </strong>
              </div>
            </div>
          )}

          <div className={presentationMode ? "h-96 w-full" : "h-80 w-full"}>
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart
                data={forecastChartData}
                margin={{ top: 14, right: 18, left: 8, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="hourLabel" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis
                  domain={["auto", "auto"]}
                  tick={{ fontSize: 11, fill: "#64748B" }}
                  tickFormatter={(v: number) => `${v.toFixed(0)} MW`}
                  width={62}
                />
                <Tooltip
                  formatter={(value: unknown, name: unknown) => {
                    if (Array.isArray(value) && value.length === 2) {
                      return [`${value[0]} MW – ${value[1]} MW`, String(name ?? "")];
                    }
                    return [
                      typeof value === "number" ? formatMw(value * 1000) : String(value ?? ""),
                      String(name ?? ""),
                    ];
                  }}
                />
                <Legend />
                {forecastChartData.some((d) => d.confidence_band_mw !== undefined) && (
                  <Area
                    type="monotone"
                    dataKey="confidence_band_mw"
                    name="90% Confidence Interval"
                    stroke="none"
                    fill="#EFF6FF"
                    fillOpacity={0.9}
                  />
                )}
                {activePeakAnalysis?.configured_capacity_kw && (
                  <ReferenceLine
                    y={activePeakAnalysis.configured_capacity_kw / 1000}
                    stroke="#DC2626"
                    strokeDasharray="4 4"
                    label={{
                      value: `Simulated Capacity (${Math.round(
                        activePeakAnalysis.configured_capacity_kw / 1000
                      )} MW)`,
                      position: "insideTopRight",
                      fill: "#DC2626",
                      fontSize: 11,
                    }}
                  />
                )}
                {forecastChartData.some((d) => d.actual_mw !== undefined) && (
                  <Line
                    type="monotone"
                    dataKey="actual_mw"
                    name="Actual Historical Demand"
                    stroke="#0F172A"
                    strokeWidth={2}
                    dot={{ r: 2 }}
                    activeDot={{ r: 4.5 }}
                  />
                )}
                <Line
                  type="monotone"
                  dataKey="predicted_mw"
                  name="Predicted Demand"
                  stroke="#1D4ED8"
                  strokeWidth={2.5}
                  dot={{ r: 2.5 }}
                  activeDot={{ r: 5 }}
                />
                <ReferenceDot
                  x={forecastStats.peakTime}
                  y={Number((forecastStats.peakKw / 1000).toFixed(2))}
                  r={6}
                  fill="#DC2626"
                  stroke="#FFFFFF"
                  strokeWidth={2}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </SectionCard>
      )}

      {/* Historical Demand Time-Series */}
      <SectionCard
        title="Historical Electricity Consumption"
        subtitle={
          historySummary
            ? `${historySummary.count} hourly observations prior to ${replayDate} (Avg: ${formatMw(
                historySummary.avgKw
              )}, Peak: ${formatMw(historySummary.peakKw)})`
            : "Actual historical observations leading up to the selected forecast date."
        }
        actions={
          <div className="flex flex-wrap items-center gap-1.5">
            {(["24h", "7d", "30d", "custom"] as HistoryRange[]).map((range) => (
              <button
                key={range}
                type="button"
                onClick={() => setHistoryRange(range)}
                className={`rounded-md border px-2.5 py-1 text-[12px] font-medium ${
                  historyRange === range
                    ? "border-[#1D4ED8] bg-[#EFF6FF] text-[#1D4ED8]"
                    : "border-[#E2E8F0] bg-white text-[#334155] hover:bg-[#F8FAFC]"
                }`}
              >
                {range === "24h"
                  ? "24 Hours"
                  : range === "7d"
                  ? "7 Days"
                  : range === "30d"
                  ? "30 Days"
                  : "Custom Range"}
              </button>
            ))}
          </div>
        }
      >
        {historyRange === "custom" && (
          <div className="mb-4 flex flex-wrap items-center gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
            <label className="text-[12px] font-medium text-[#334155]">
              From{" "}
              <input
                type="date"
                min="2012-01-01"
                max="2026-05-31"
                value={customStartDate}
                onChange={(e) => setCustomStartDate(e.target.value)}
                className="ml-1 rounded border border-[#E2E8F0] bg-white px-2 py-1 text-[12px]"
              />
            </label>
            <label className="text-[12px] font-medium text-[#334155]">
              To{" "}
              <input
                type="date"
                min="2012-01-01"
                max="2026-05-31"
                value={customEndDate}
                onChange={(e) => setCustomEndDate(e.target.value)}
                className="ml-1 rounded border border-[#E2E8F0] bg-white px-2 py-1 text-[12px]"
              />
            </label>
          </div>
        )}

        {historyError ? (
          <ErrorBanner title="Failed to load history" message={historyError} />
        ) : historyLoading ? (
          <LoadingState label="Loading historical observations..." />
        ) : historyChartData.length === 0 ? (
          <EmptyState
            title="No observations in selected range"
            description="Adjust the date range within 2012-01-01 to 2014-12-31."
          />
        ) : (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={historyChartData} margin={{ top: 8, right: 16, left: 8, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#64748B" }} minTickGap={24} />
                <YAxis
                  domain={["auto", "auto"]}
                  tick={{ fontSize: 11, fill: "#64748B" }}
                  tickFormatter={(v: number) => `${v.toFixed(0)} MW`}
                  width={60}
                />
                <Tooltip
                  formatter={(v: unknown) => [
                    typeof v === "number" ? formatMw(v * 1000) : String(v ?? ""),
                    "Observed Demand",
                  ]}
                />
                <Line
                  type="monotone"
                  dataKey="avg_power_mw"
                  name="Observed Demand"
                  stroke="#1D4ED8"
                  strokeWidth={2}
                  dot={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </SectionCard>

      {/* Hourly Predictions Table */}
      {activeForecast && !presentationMode && (
        <SectionCard title="Hourly Predictions">
          <div className="max-h-80 overflow-x-auto rounded-lg border border-[#E2E8F0]">
            <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-[13px]">
              <thead className="sticky top-0 bg-[#F8FAFC] text-[#64748B]">
                <tr>
                  <th className="px-3.5 py-2.5 font-medium">Time (UTC)</th>
                  <th className="px-3.5 py-2.5 font-medium">Predicted Demand</th>
                  <th className="px-3.5 py-2.5 font-medium">Actual Historical</th>
                  <th className="px-3.5 py-2.5 font-medium">Capacity Utilization</th>
                  <th className="px-3.5 py-2.5 font-medium">Demand Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0] bg-white text-[#334155]">
                {activeForecast.predictions.map((p) => {
                  const isPeak = forecastStats?.peakTimestamp === p.timestamp_start;
                  const actualKw = actualByHourKey.get(p.timestamp_start.slice(0, 13));
                  const riskInfo = riskByStep.get(p.horizon_step);
                  return (
                    <tr key={p.horizon_step} className={isPeak ? "bg-[#FEF2F2]/60 font-medium" : ""}>
                      <td className="px-3.5 py-2">
                        {formatShortDate(p.timestamp_start)} {isPeak ? "(Peak)" : ""}
                      </td>
                      <td className="px-3.5 py-2 font-medium text-[#0F172A]">
                        {formatMw(p.predicted_kw)}
                      </td>
                      <td className="px-3.5 py-2">
                        {actualKw !== undefined ? formatMw(actualKw) : "—"}
                      </td>
                      <td className="px-3.5 py-2">
                        {riskInfo?.utilPct !== null && riskInfo?.utilPct !== undefined
                          ? `${riskInfo.utilPct.toFixed(1)}%`
                          : "—"}
                      </td>
                      <td className="px-3.5 py-2">{riskInfo?.risk ?? "NORMAL"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="mt-4">
            <CollapsibleSection title="Technical Forecasting Details">
              <div className="grid gap-3 text-[12px] text-[#334155] sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <strong className="text-[#0F172A]">Run ID:</strong> {activeForecast.run_id}
                </div>
                <div>
                  <strong className="text-[#0F172A]">Model Version:</strong>{" "}
                  {activeForecast.model_version}
                </div>
                <div>
                  <strong className="text-[#0F172A]">Strategy:</strong>{" "}
                  {activeForecast.forecast_strategy}
                </div>
                <div>
                  <strong className="text-[#0F172A]">History Rows Used:</strong>{" "}
                  {activeForecast.history_rows_used}
                </div>
              </div>
            </CollapsibleSection>
          </div>
        </SectionCard>
      )}
    </div>
  );
}
