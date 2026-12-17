import { useEffect, useRef, useState } from "react";
import { CalendarClock, Download, Info, Play } from "lucide-react";
import {
  CartesianGrid,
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
import { finalApi, type FinalForecastResponse } from "../../api/finalClient";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import {
  Card,
  INPUT_CLS,
  KpiCard,
  MetricStrip,
  PageHeader,
  PrimaryButton,
  SecondaryButton,
  SecondaryLink,
  SectionHeader,
} from "../../components/ui/DesignSystem";
import { useGlobalDate } from "../../context/GlobalDateContext";

export function FinalForecastingPage({ onNavigate }: { onNavigate: (tab: string) => void }) {
  const { selectedDate: forecastDate, setSelectedDate: setForecastDate } = useGlobalDate();
  const [scope, setScope] = useState<"building" | "flat">("building");
  const [flatNo, setFlatNo] = useState("305");
  const [data, setData] = useState<FinalForecastResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestSeqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  const runForecast = async (
    nextScope = scope,
    nextFlat = flatNo,
    nextDate = forecastDate
  ) => {
    const seq = ++requestSeqRef.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    setData(null);
    try {
      const res = await finalApi.generateForecast(
        {
          scope: nextScope,
          target_id: nextScope === "flat" ? nextFlat : null,
          forecast_date: nextDate,
        },
        controller.signal
      );
      if (seq !== requestSeqRef.current) return;
      setData(res);
      if (nextScope === "building") {
        void finalApi.setLiveForecastSelection(nextDate, nextDate).catch(() => {});
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (seq !== requestSeqRef.current) return;
      setError(err instanceof Error ? err.message : "Forecast generation failed.");
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void runForecast(scope, flatNo, forecastDate);
  }, [forecastDate]);

  const actPeakPt =
    data?.has_actuals && data.actual_peak_hour
      ? data.predictions.find((p) => p.hour === data.actual_peak_hour)
      : undefined;
  const predPeakPt = data
    ? data.predictions.find((p) => p.hour === data.predicted_peak_hour)
    : undefined;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Demand Forecasting"
        subtitle="Compare causal 24-hour predictions against actual smart-meter observations on identical timestamps."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <SecondaryLink
              href={finalApi.demandForecastPdfUrl({
                scope: data?.scope ?? scope,
                target_id: (data?.scope ?? scope) === "flat" ? (data?.target_id ?? flatNo) : null,
                forecast_date: data?.forecast_date ?? forecastDate,
              })}
              download
            >
              <Download className="h-[18px] w-[18px] text-[#075985]" />
              Download Demand Forecast Report (PDF)
            </SecondaryLink>
            <SecondaryButton onClick={() => onNavigate("optimization")}>
              Optimize Building Peak
            </SecondaryButton>
          </div>
        }
      />

      <Card>
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Forecasting Scope</label>
            <select
              value={scope}
              onChange={(e) => setScope(e.target.value as "building" | "flat")}
              className={`mt-1.5 ${INPUT_CLS}`}
            >
              <option value="building">Entire Building (GreenView Residency · 200 Flats)</option>
              <option value="flat">Individual Flat (Select Any Flat 101–2010)</option>
            </select>
          </div>

          {scope === "flat" && (
            <div>
              <label className="block text-[12px] font-medium text-[#64748B]">Flat Number</label>
              <input
                type="text"
                value={flatNo}
                onChange={(e) => setFlatNo(e.target.value.trim())}
                placeholder="e.g. 305"
                className={`mt-1.5 ${INPUT_CLS} !w-28 tabular-nums`}
              />
            </div>
          )}

          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Forecast Date</label>
            <input
              type="date"
              value={forecastDate}
              min="2024-01-08"
              max="2028-12-31"
              onChange={(e) => setForecastDate(e.target.value)}
              className={`mt-1.5 ${INPUT_CLS}`}
            />
          </div>

          <PrimaryButton onClick={() => void runForecast()} disabled={loading}>
            <Play className="h-[18px] w-[18px]" />
            Predict Next 24 Hours
          </PrimaryButton>
        </div>
      </Card>

      {error && <ErrorBanner title="Forecast error" message={error} />}
      {loading && <LoadingState label={`Generating 24-hour causal forecast for ${forecastDate}...`} />}

      {!loading && data && data.forecast_date !== forecastDate && (
        <div className="rounded-[8px] border border-[#FDE68A] bg-[#FFFBEB] px-4 py-3 text-[13px] text-[#92400E]">
          Forecast results for <strong>{forecastDate}</strong> are not yet loaded. Click{" "}
          <strong>Predict Next 24 Hours</strong> to generate predictions for this date.
        </div>
      )}

      {data && data.forecast_date === forecastDate && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[#E2E8F0] bg-white px-4 py-2.5 text-[13px] text-[#334155]">
            <span>
              <strong>{data.target_id}</strong> · Forecast Date: <strong>{data.forecast_date}</strong>
              {typeof data.days_beyond_dataset === "number" && data.days_beyond_dataset > 0 && (
                <span className="ml-2 text-[#64748B]">
                  ({data.days_beyond_dataset} day(s) beyond {data.last_historical_date ?? "2026-12-10"})
                </span>
              )}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {data.horizon_tier && data.horizon_tier !== "historical" && (
                <span className="rounded-[6px] border border-[#FDE68A] bg-[#FFFBEB] px-2.5 py-0.5 text-[12px] font-semibold text-[#92400E]">
                  {data.horizon_tier === "short_term"
                    ? "Short-Term Horizon (1–7d)"
                    : data.horizon_tier === "medium_term"
                    ? "Medium-Term Horizon (8–30d)"
                    : "Long-Term Horizon (>30d)"}
                </span>
              )}
              <span className="rounded-md bg-[#0A3D6B] px-2.5 py-0.5 text-[11.5px] font-medium text-white">
                {data.date_category === "held_out_test"
                  ? "Historical Evaluation Mode (Held-Out Test)"
                  : data.date_category === "future_forecast"
                  ? "Future Forecasting Mode"
                  : "Historical Evaluation Mode"}
              </span>
            </div>
          </div>

          {!data.has_actuals && (
            <div className="flex items-start gap-3 rounded-[8px] border border-[#BAE6FD] bg-[#F0F9FF] px-4 py-3 text-[13px] text-[#075985]">
              <Info className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <p className="font-semibold">
                  {data.status_message ?? "Actual electricity readings are not yet available for this date."}
                </p>
                <p className="mt-0.5 text-[12px] text-[#334155]">
                  {data.reliability_note ??
                    "Predictions are generated recursively from the last historical observation (2026-12-10). Uncertainty increases for distant future dates."}
                </p>
              </div>
            </div>
          )}

          {data.has_actuals ? (
            <MetricStrip
              items={[
                {
                  label: "Predicted Peak Demand",
                  value: `${data.predicted_peak_kw.toFixed(2)} kW`,
                  rightNote: `@ ${data.predicted_peak_hour}`,
                  tone: "primary",
                },
                {
                  label: "Actual Peak Demand",
                  value:
                    data.actual_peak_kw !== null
                      ? `${data.actual_peak_kw.toFixed(2)} kW`
                      : "N/A",
                  rightNote: data.actual_peak_hour ? `@ ${data.actual_peak_hour}` : undefined,
                  tone: "neutral",
                },
                {
                  label: "24-Hour Accuracy",
                  value: data.wape_pct !== null ? `${data.wape_pct.toFixed(2)}% WAPE` : "—",
                  rightNote: `R² ${data.r2_score?.toFixed(4) ?? "-"} · MAE ${data.mae_kw?.toFixed(1) ?? "-"} kW`,
                  tone: "success",
                },
              ]}
            />
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <KpiCard
                label="Predicted Peak Demand"
                value={`${data.predicted_peak_kw.toFixed(2)} kW`}
                subtext={`Expected peak time: ${data.predicted_peak_hour}`}
                icon={Play}
                tone="primary"
              />
              <KpiCard
                label="Predicted Daily Energy"
                value={`${(
                  data.predicted_daily_kwh ??
                  data.predictions.reduce((acc, p) => acc + p.predicted_kw, 0)
                ).toFixed(2)} kWh`}
                subtext={`24 hourly predictions for ${data.forecast_date}`}
              />
              <KpiCard
                label="Distance Beyond Historical Data"
                value={`+${data.days_beyond_dataset ?? 1} Day(s)`}
                subtext={`Last historical observation: ${data.last_historical_date ?? "2026-05-31"}`}
                icon={CalendarClock}
              />
            </div>
          )}

          <Card>
            <SectionHeader
              title={
                data.has_actuals
                  ? `Actual vs Predicted 24-Hour Electricity Demand — ${data.target_id} (${data.forecast_date})`
                  : `Predicted 24-Hour Electricity Demand — ${data.target_id} (${data.forecast_date})`
              }
              subtitle={
                data.has_actuals
                  ? "Dark blue solid line shows actual consumption; green dashed line shows causal 24h prediction on the exact same hourly timestamps."
                  : "Future Forecasting Mode: Displays recursive 24-hour predicted demand and expected peak (actuals unavailable for this date)."
              }
            />
            <div className="mt-4 h-80 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.predictions}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="hour" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                  <Tooltip />
                  <Legend />
                  {data.has_actuals && (
                    <Line
                      type="monotone"
                      dataKey="actual_kw"
                      name="Actual Demand (kW)"
                      stroke="#0A3D6B"
                      strokeWidth={2.25}
                      dot={{ r: 2 }}
                    />
                  )}
                  <Line
                    type="monotone"
                    dataKey="predicted_kw"
                    name="Predicted Demand (kW)"
                    stroke="#16A34A"
                    strokeWidth={2.25}
                    strokeDasharray="6 4"
                    dot={{ r: 2 }}
                  />
                  {actPeakPt && actPeakPt.actual_kw !== null && (
                    <>
                      <ReferenceLine
                        x={actPeakPt.hour}
                        stroke="#075985"
                        strokeDasharray="3 3"
                        label={{
                          value: `Actual Peak ${actPeakPt.actual_kw.toFixed(1)} kW`,
                          position: "top",
                          fill: "#075985",
                          fontSize: 11,
                          fontWeight: 600,
                        }}
                      />
                      <ReferenceDot
                        x={actPeakPt.hour}
                        y={actPeakPt.actual_kw}
                        r={8}
                        fill="#075985"
                        stroke="#FFFFFF"
                        strokeWidth={2.5}
                      />
                    </>
                  )}
                  {predPeakPt && (
                    <>
                      <ReferenceLine
                        x={predPeakPt.hour}
                        stroke="#059669"
                        strokeDasharray="3 3"
                        label={{
                          value: `Pred Peak ${predPeakPt.predicted_kw.toFixed(1)} kW`,
                          position: "insideTopRight",
                          fill: "#059669",
                          fontSize: 11,
                          fontWeight: 600,
                        }}
                      />
                      <ReferenceDot
                        x={predPeakPt.hour}
                        y={predPeakPt.predicted_kw}
                        r={8}
                        fill="#059669"
                        stroke="#FFFFFF"
                        strokeWidth={2.5}
                      />
                    </>
                  )}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>

          {!data.has_actuals && data.multi_horizon_eval && data.multi_horizon_eval.length > 0 && (
            <Card>
              <SectionHeader
                title="Historical Model Reliability Reference (Held-Out Test Split — Not Future Accuracy)"
                subtitle="Recursive multi-step accuracy measured on historical held-out test windows. Long-term future dates carry higher uncertainty than short-term horizons."
              />
              <div className="mt-3 overflow-x-auto rounded-[8px] border border-[#E2E8F0]">
                <table className="w-full text-left text-[13px]">
                  <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[12px] font-semibold text-[#64748B]">
                    <tr>
                      <th className="px-4 py-2">Evaluated Horizon</th>
                      <th className="px-4 py-2 text-right">Test Windows</th>
                      <th className="px-4 py-2 text-right">MAE (kW)</th>
                      <th className="px-4 py-2 text-right">RMSE (kW)</th>
                      <th className="px-4 py-2 text-right">WAPE (%)</th>
                      <th className="px-4 py-2 text-right">R²</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E2E8F0] bg-white">
                    {data.multi_horizon_eval.map((row) => (
                      <tr key={row.horizon_days}>
                        <td className="px-4 py-2 font-medium text-[#0F172A]">
                          {row.horizon_days}-Day Recursive
                        </td>
                        <td className="px-4 py-2 text-right tabular-nums text-[#475569]">
                          {row.windows}
                        </td>
                        <td className="px-4 py-2 text-right tabular-nums text-[#0F172A]">
                          {row.mae_kw.toFixed(2)}
                        </td>
                        <td className="px-4 py-2 text-right tabular-nums text-[#0F172A]">
                          {row.rmse_kw.toFixed(2)}
                        </td>
                        <td className="px-4 py-2 text-right tabular-nums text-[#075985]">
                          {row.wape_pct.toFixed(2)}%
                        </td>
                        <td className="px-4 py-2 text-right tabular-nums text-[#059669]">
                          {row.r2_score !== null ? row.r2_score.toFixed(4) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          <details className="rounded-[10px] border border-[#E2E8F0] bg-white p-5">
            <summary className="cursor-pointer text-[14px] font-semibold text-[#0F172A]">
              24-Hour Forecast Table &amp; Consumption Downloads
            </summary>
            <div className="mt-4 overflow-x-auto rounded-[8px] border border-[#E2E8F0]">
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[12px] font-semibold text-[#64748B]">
                  <tr>
                    <th className="px-4 py-2.5">Hour</th>
                    <th className="px-4 py-2.5 text-right">Predicted (kW)</th>
                    <th className="px-4 py-2.5 text-right">Actual (kW)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0] bg-white">
                  {data.predictions.map((p) => {
                    const isPeak =
                      p.hour === data.predicted_peak_hour || p.hour === data.actual_peak_hour;
                    return (
                      <tr
                        key={p.timestamp}
                        className={isPeak ? "bg-[#FEF2F2]/60 font-semibold" : "hover:bg-[#F8FAFC]"}
                      >
                        <td className="px-4 py-2 font-medium tabular-nums text-[#0F172A]">
                          {p.hour}
                          {p.hour === data.actual_peak_hour && (
                            <span className="ml-2 rounded bg-[#FEF2F2] px-1.5 py-0.5 text-[11px] font-medium text-[#DC2626]">
                              Actual Peak
                            </span>
                          )}
                          {p.hour === data.predicted_peak_hour && (
                            <span className="ml-1.5 rounded bg-[#ECFDF5] px-1.5 py-0.5 text-[11px] font-medium text-[#059669]">
                              Predicted Peak
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-2 text-right tabular-nums text-[#059669]">
                          {p.predicted_kw.toFixed(2)}
                        </td>
                        <td className="px-4 py-2 text-right tabular-nums text-[#075985]">
                          {p.actual_kw !== null ? p.actual_kw.toFixed(2) : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex flex-wrap gap-3 text-[13px]">
              <SecondaryLink href={finalApi.downloadUrl("building_consumption", "csv")} download>
                <Download className="h-[18px] w-[18px]" /> Building Hourly (CSV)
              </SecondaryLink>
              <SecondaryLink
                href={finalApi.downloadUrl("building_consumption", "xlsx")}
                download
                className="!border-[#0369A1] !bg-[#0369A1] !text-white hover:!bg-[#075985]"
              >
                <Download className="h-[18px] w-[18px]" /> Building Hourly (Excel)
              </SecondaryLink>
              <a href={finalApi.downloadUrl("flat_consumption", "csv")} download className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] px-3 py-1.5 hover:bg-[#F8FAFC]">
                <Download className="h-3.5 w-3.5" /> Flat Hourly 7-Day (CSV)
              </a>
              <a href={finalApi.downloadUrl("appliances_inventory", "xlsx")} download className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] px-3 py-1.5 hover:bg-[#F8FAFC]">
                <Download className="h-3.5 w-3.5" /> Appliance Inventory (Excel)
              </a>
            </div>
          </details>
        </>
      )}
    </div>
  );
}
