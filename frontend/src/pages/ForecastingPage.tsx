import { useEffect, useRef, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState, ErrorBanner, KpiCard, LoadingState } from "../components/StatePanel";
import { ProvenanceTag } from "../components/StatusBadge";
import { useAppState } from "../context/AppStateContext";
import type { ForecastingMetricsResponse, HistoryPoint } from "../types/api";
import { formatKw, formatKwh, formatShortHour } from "../utils/formatting";

const REPLAY_PRESETS = [
  { label: "2014-07-22 (Opening Test Day)", value: "2014-07-22T00:00:00" },
  { label: "2014-08-08 (High Demand Accurate)", value: "2014-08-08T00:00:00" },
  { label: "2014-08-26 (Peak Test Demand Day)", value: "2014-08-26T00:00:00" },
  { label: "2014-09-24 (Median Normal Autumn)", value: "2014-09-24T00:00:00" },
  { label: "2014-10-23 (Elevated Forecast Error)", value: "2014-10-23T00:00:00" },
  { label: "2014-12-25 (Christmas Holiday Anomaly)", value: "2014-12-25T00:00:00" },
];

export function ForecastingPage() {
  const { client, activeDataset, activeForecast, setActiveForecastClean } = useAppState();

  const [originInput, setOriginInput] = useState(
    activeForecast ? activeForecast.forecast_origin : "2014-07-22T00:00:00"
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [historyTail, setHistoryTail] = useState<HistoryPoint[]>([]);
  const [metrics, setMetrics] = useState<ForecastingMetricsResponse | null>(null);
  const reqAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    client
      .getForecastingMetrics(ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted) setMetrics(res);
      })
      .catch(() => {
        /* Handled cleanly if metrics artifacts are not yet generated */
      });
    return () => ctrl.abort();
  }, [client]);

  useEffect(() => {
    if (!activeForecast) return;
    const ctrl = new AbortController();
    const originMs = Date.parse(activeForecast.forecast_origin);
    const lookbackStart = new Date(originMs - 24 * 3600 * 1000).toISOString().slice(0, 19);
    const originMinusOne = new Date(originMs - 3600 * 1000).toISOString().slice(0, 19);

    client
      .getHistory(
        {
          dataset_id: activeForecast.dataset_id,
          start_timestamp: lookbackStart,
          end_timestamp: originMinusOne,
          limit: 24,
        },
        ctrl.signal
      )
      .then((res) => {
        if (!ctrl.signal.aborted) setHistoryTail(res.items);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setHistoryTail([]);
      });
    return () => ctrl.abort();
  }, [client, activeForecast]);

  const handleRunForecast = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!originInput.trim()) {
      setError("Please select or enter a valid forecast origin timestamp.");
      return;
    }

    reqAbortRef.current?.abort();
    const ctrl = new AbortController();
    reqAbortRef.current = ctrl;

    setLoading(true);
    setError(null);
    try {
      const fc = await client.createForecast(
        {
          forecast_origin: originInput.trim(),
          dataset_id: activeDataset?.dataset_id,
          execution_mode: "historical_replay",
        },
        ctrl.signal
      );
      if (!ctrl.signal.aborted) {
        setActiveForecastClean(fc);
      }
    } catch (err) {
      if (!ctrl.signal.aborted) {
        setError(err instanceof Error ? err.message : "Forecast generation failed");
      }
    } finally {
      if (!ctrl.signal.aborted) {
        setLoading(false);
      }
    }
  };

  const chartData = [
    ...historyTail.map((pt) => ({
      hourLabel: `H ${formatShortHour(pt.timestamp_start)}`,
      timestamp: pt.timestamp_start,
      actual_kw: Number(pt.avg_power_kw.toFixed(2)),
      predicted_kw: null as number | null,
    })),
    ...(activeForecast?.predictions.map((pt) => ({
      hourLabel: `F ${formatShortHour(pt.timestamp_start)}`,
      timestamp: pt.timestamp_start,
      actual_kw: null as number | null,
      predicted_kw: Number(pt.predicted_kw.toFixed(2)),
    })) ?? []),
  ];

  const selectedModelMeta = (metrics?.selected_model?.frozen_selection ?? {}) as Record<
    string,
    unknown
  >;
  const testMetricsMeta = (metrics?.selected_model?.test_metrics ?? {}) as Record<
    string,
    unknown
  >;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold text-slate-900">24-Hour Demand Forecasting</h2>
          <p className="text-sm text-slate-600">
            Generate deterministic 24-hour predictions strictly from archived historical observations
            prior to the chosen forecast origin (historical replay mode).
          </p>
        </div>
        <ProvenanceTag kind="forecast" />
      </div>

      <form
        onSubmit={handleRunForecast}
        className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="grid gap-4 md:grid-cols-3 md:items-end">
          <div>
            <label
              htmlFor="replay-preset-select"
              className="block text-xs font-semibold text-slate-700"
            >
              Held-Out Replay Date Preset
            </label>
            <select
              id="replay-preset-select"
              value={originInput}
              onChange={(e) => setOriginInput(e.target.value)}
              className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
            >
              {REPLAY_PRESETS.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="forecast-origin-input"
              className="block text-xs font-semibold text-slate-700"
            >
              Forecast Origin Timestamp (ISO-8601)
            </label>
            <input
              id="forecast-origin-input"
              type="text"
              value={originInput}
              onChange={(e) => setOriginInput(e.target.value)}
              placeholder="2014-07-22T00:00:00"
              className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900"
            />
          </div>

          <div>
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-md bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-700 disabled:opacity-60"
            >
              {loading ? "Generating 24h Forecast..." : "Generate Forecast"}
            </button>
          </div>
        </div>
      </form>

      {error && <ErrorBanner title="Forecast error" message={error} />}
      {loading && <LoadingState label="Running approved forecasting model..." />}

      {!activeForecast && !loading ? (
        <EmptyState
          title="No active 24h forecast"
          description="Select a historical replay origin timestamp above and click Generate Forecast."
        />
      ) : null}

      {activeForecast && !loading && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Predicted Peak Demand"
              value={formatKw(activeForecast.summary_peak_kw)}
              badge={<ProvenanceTag kind="forecast" />}
            />
            <KpiCard
              label="24h Predicted Energy"
              value={formatKwh(activeForecast.summary_total_kwh)}
              badge={<ProvenanceTag kind="forecast" />}
            />
            <KpiCard
              label="Model & Strategy"
              value={activeForecast.model_version}
              subtext={`Strategy: ${activeForecast.forecast_strategy} | Family: ${activeForecast.model_family}`}
            />
            <KpiCard
              label="History Lookback"
              value={`${activeForecast.history_rows_used} hours`}
              subtext={`${activeForecast.history_start} to ${activeForecast.history_end}`}
            />
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-900">
                Historical Lookback (Actual) vs Next 24 Hours (Forecast)
              </h3>
              <span className="text-xs text-slate-500">
                Uncertainty intervals: {activeForecast.uncertainty_method}
              </span>
            </div>
            <div className="h-80 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 8, right: 16, left: 16, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="hourLabel" tick={{ fontSize: 11 }} interval={3} />
                  <YAxis tick={{ fontSize: 11 }} unit=" kW" width={92} />
                  <Tooltip />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="actual_kw"
                    name="Historical Actual Demand (kW)"
                    stroke="#475569"
                    strokeWidth={2}
                    dot={false}
                    connectNulls={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="predicted_kw"
                    name="24h Forecast Demand (kW)"
                    stroke="#0284c7"
                    strokeWidth={2.5}
                    dot={{ r: 2 }}
                    connectNulls={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </>
      )}

      {metrics && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900">
            Approved Model Offline Evaluation Summary
          </h3>
          <p className="mt-1 text-xs text-slate-600">
            Loaded live from Module 08 model card (`selected_trial_id ={" "}
            {String(selectedModelMeta.selected_trial_id ?? "unknown")}`).
          </p>
          <div className="mt-3 grid gap-3 sm:grid-cols-4 text-xs">
            <div className="rounded bg-slate-50 p-3">
              <p className="text-slate-500">Held-Out Test WAPE</p>
              <p className="mt-1 text-base font-bold text-slate-900">
                {typeof testMetricsMeta.wape_pct === "number"
                  ? `${testMetricsMeta.wape_pct.toFixed(3)}%`
                  : "N/A"}
              </p>
            </div>
            <div className="rounded bg-slate-50 p-3">
              <p className="text-slate-500">Held-Out Test MAE</p>
              <p className="mt-1 text-base font-bold text-slate-900">
                {typeof testMetricsMeta.mae_kw === "number"
                  ? formatKw(testMetricsMeta.mae_kw)
                  : "N/A"}
              </p>
            </div>
            <div className="rounded bg-slate-50 p-3">
              <p className="text-slate-500">Held-Out Test RMSE</p>
              <p className="mt-1 text-base font-bold text-slate-900">
                {typeof testMetricsMeta.rmse_kw === "number"
                  ? formatKw(testMetricsMeta.rmse_kw)
                  : "N/A"}
              </p>
            </div>
            <div className="rounded bg-slate-50 p-3">
              <p className="text-slate-500">Held-Out Test R²</p>
              <p className="mt-1 text-base font-bold text-slate-900">
                {typeof testMetricsMeta.r2_score === "number"
                  ? testMetricsMeta.r2_score.toFixed(4)
                  : "N/A"}
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
