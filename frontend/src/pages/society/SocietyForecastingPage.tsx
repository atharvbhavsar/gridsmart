import { useEffect, useState } from "react";
import { Activity, Clock, Play, TrendingUp, Zap } from "lucide-react";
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
import { societyApi, type SocietyForecastResponse } from "../../api/societyClient";
import { Card, KpiCard, PageHeader, SectionHeader } from "../../components/ui/DesignSystem";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";

export function SocietyForecastingPage({ onNavigate }: { onNavigate: (tab: string) => void }) {
  const [scope, setScope] = useState<"society" | "building" | "flat">("society");
  const [targetId, setTargetId] = useState<string>("BLD_A");
  const [flatInput, setFlatInput] = useState<string>("A-101");
  const [forecastDate, setForecastDate] = useState<string>("2026-05-15");
  const [data, setData] = useState<SocietyForecastResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runForecast = async (
    nextScope = scope,
    nextTarget = nextScope === "building" ? targetId : nextScope === "flat" ? flatInput : null,
    nextDate = forecastDate
  ) => {
    setLoading(true);
    setError(null);
    try {
      const res = await societyApi.generateForecast({
        scope: nextScope,
        target_id: nextTarget,
        forecast_date: nextDate,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate forecast.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void runForecast("society", null, "2026-05-15");
  }, []);

  const chartData = data
    ? [
        ...data.historical.slice(-12).map((h) => ({
          label: `Prev ${h.hour}`,
          actual_kw: h.actual_kw,
          predicted_kw: null as number | null,
        })),
        ...data.predictions.map((p) => ({
          label: p.hour,
          actual_kw: p.actual_kw ?? null,
          predicted_kw: p.predicted_kw,
        })),
      ]
    : [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Society, Building & Flat Demand Forecasting"
        subtitle="Generate 24-hour demand predictions using the GreenView Residency synthetic demonstration models (no future leakage)."
        actions={
          <button
            type="button"
            onClick={() => onNavigate("optimization")}
            className="rounded-md border border-[#1D4ED8] bg-white px-3 py-1.5 text-[13px] font-semibold text-[#1D4ED8] hover:bg-[#EFF6FF]"
          >
            Proceed to Optimization
          </button>
        }
      />

      <Card>
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Forecast Scope</label>
            <select
              value={scope}
              onChange={(e) => setScope(e.target.value as "society" | "building" | "flat")}
              className="mt-1 rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-[13px]"
            >
              <option value="society">Entire Society (200 Flats + Common Area)</option>
              <option value="building">Individual Building (A, B, C, or D)</option>
              <option value="flat">Individual Flat (Shared Flat Model)</option>
            </select>
          </div>

          {scope === "building" && (
            <div>
              <label className="block text-[12px] font-medium text-[#64748B]">Building</label>
              <select
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
                className="mt-1 rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-[13px]"
              >
                <option value="BLD_A">Building A</option>
                <option value="BLD_B">Building B</option>
                <option value="BLD_C">Building C</option>
                <option value="BLD_D">Building D</option>
              </select>
            </div>
          )}

          {scope === "flat" && (
            <div>
              <label className="block text-[12px] font-medium text-[#64748B]">Flat Number</label>
              <input
                type="text"
                value={flatInput}
                onChange={(e) => setFlatInput(e.target.value.toUpperCase())}
                placeholder="A-101"
                className="mt-1 w-28 rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-[13px]"
              />
            </div>
          )}

          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Forecast Date</label>
            <input
              type="date"
              value={forecastDate}
              min="2024-01-08"
              max="2026-06-01"
              onChange={(e) => setForecastDate(e.target.value)}
              className="mt-1 rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-[13px]"
            />
          </div>

          <button
            type="button"
            onClick={() => void runForecast()}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-md bg-[#1D4ED8] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#1E40AF] disabled:opacity-60"
          >
            <Play className="h-4 w-4" />
            Generate 24h Forecast
          </button>

          <button
            type="button"
            onClick={() => {
              setForecastDate("2026-06-01");
              void runForecast(scope, scope === "building" ? targetId : scope === "flat" ? flatInput : null, "2026-06-01");
            }}
            className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-[12px] font-medium text-[#334155] hover:bg-[#F1F5F9]"
          >
            June 1, 2026 (Post-Dataset Future)
          </button>
        </div>
      </Card>

      {error && <ErrorBanner title="Forecast error" message={error} />}
      {loading && <LoadingState label="Generating 24-hour demand forecast..." />}

      {data && (
        <>
          <div className="rounded-lg border border-[#E2E8F0] bg-[#EFF6FF] px-4 py-2 text-[12px] text-[#1E40AF]">
            <strong>Synthetic Demonstration Forecast:</strong> {data.disclaimer}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Predicted Peak Demand"
              value={`${data.peak_kw.toFixed(1)} kW`}
              subtext={`Scope: ${data.scope.toUpperCase()} (${data.target_id})`}
              icon={Zap}
            />
            <KpiCard
              label="Expected Peak Hour"
              value={data.peak_hour}
              subtext={`Date: ${data.forecast_date}`}
              icon={Clock}
            />
            <KpiCard
              label="Average Demand"
              value={`${data.avg_kw.toFixed(1)} kW`}
              subtext="24-hour mean"
              icon={Activity}
            />
            <KpiCard
              label="Predicted Daily Energy"
              value={`${data.total_kwh.toLocaleString()} kWh`}
              subtext={data.execution_mode === "future_forecast" ? "Future Horizon" : "Historical Replay"}
              icon={TrendingUp}
            />
          </div>

          <Card>
            <SectionHeader
              title="Historical Baseline & Next 24-Hour Predicted Demand"
              subtitle="Prior 12-hour observed load followed by 24-hour predicted trajectory (with actuals overlay where available)."
            />
            <div className="mt-4 h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                  <Tooltip />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="actual_kw"
                    name="Observed Actual (kW)"
                    stroke="#0F172A"
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="predicted_kw"
                    name="Predicted 24h (kW)"
                    stroke="#1D4ED8"
                    strokeWidth={2.5}
                    dot={{ r: 2 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
