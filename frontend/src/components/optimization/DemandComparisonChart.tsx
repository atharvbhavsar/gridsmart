import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { OptimizationResult } from "../../types/api";
import { formatMw, formatShortHour } from "../../utils/formatting";
import { buildOptimizationExplanation } from "./optimizationUtils";

export function DemandComparisonChart({ result }: { result: OptimizationResult }) {
  const [showBackground, setShowBackground] = useState(false);

  const { chartData, origPeakPoint, optPeakPoint } = useMemo(() => {
    let maxOrig = -1;
    let maxOrigHour = "00:00";
    let maxOpt = -1;
    let maxOptHour = "00:00";

    const rows = result.timestamps.slice(0, 24).map((ts, idx) => {
      const hour = formatShortHour(ts);
      const origMw = Number(((result.original_total_kw[idx] ?? 0) / 1000).toFixed(2));
      const optMw = Number(((result.optimized_total_kw[idx] ?? 0) / 1000).toFixed(2));
      const bgMw = Number(((result.background_demand_kw[idx] ?? 0) / 1000).toFixed(2));
      if (origMw > maxOrig) {
        maxOrig = origMw;
        maxOrigHour = hour;
      }
      if (optMw > maxOpt) {
        maxOpt = optMw;
        maxOptHour = hour;
      }
      return {
        hour,
        original_mw: origMw,
        optimized_mw: optMw,
        background_mw: bgMw,
      };
    });

    return {
      chartData: rows,
      origPeakPoint: { hour: maxOrigHour, mw: maxOrig },
      optPeakPoint: { hour: maxOptHour, mw: maxOpt },
    };
  }, [result]);

  const explanation = useMemo(() => buildOptimizationExplanation(result), [result]);

  return (
    <section
      aria-label="Before vs After Demand Graph"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">3. Before vs After Demand Graph</h2>
          <p className="mt-0.5 text-xs text-slate-600">
            24-hour total electricity demand in MW (1 MW = 1,000 kW). Y-axis starts at 0 MW so peak
            reduction is shown honestly without visual exaggeration.
          </p>
        </div>

        <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700">
          <input
            type="checkbox"
            checked={showBackground}
            onChange={(e) => setShowBackground(e.target.checked)}
            className="rounded border-slate-300"
          />
          Show Fixed Background Demand
        </label>
      </div>

      <div className="mt-4 h-80 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData} margin={{ top: 14, right: 18, left: 8, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
            <YAxis
              domain={[0, "auto"]}
              tick={{ fontSize: 11 }}
              tickFormatter={(v: number) => `${v.toFixed(0)} MW`}
              width={64}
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
              dataKey="original_mw"
              name="Original Demand (MW)"
              stroke="#dc2626"
              strokeWidth={2.5}
              dot={false}
              activeDot={{ r: 5 }}
            />
            <Line
              type="monotone"
              dataKey="optimized_mw"
              name="Optimized Demand (MW)"
              stroke="#059669"
              strokeWidth={2.5}
              dot={false}
              activeDot={{ r: 5 }}
            />
            {showBackground && (
              <Line
                type="monotone"
                dataKey="background_mw"
                name="Fixed Background Demand (MW)"
                stroke="#64748b"
                strokeDasharray="4 4"
                strokeWidth={1.75}
                dot={false}
              />
            )}
            <ReferenceDot
              x={origPeakPoint.hour}
              y={origPeakPoint.mw}
              r={5.5}
              fill="#dc2626"
              stroke="#ffffff"
              strokeWidth={2}
            />
            <ReferenceDot
              x={optPeakPoint.hour}
              y={optPeakPoint.mw}
              r={5.5}
              fill="#059669"
              stroke="#ffffff"
              strokeWidth={2}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>

      <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-700">
        <strong className="text-slate-900">Why this happened:</strong> {explanation}
      </div>
    </section>
  );
}
