import { useMemo, useState } from "react";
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
import type { OptimizationResult } from "../../types/api";
import { formatMw, formatShortHour } from "../../utils/formatting";
import type { SimulationStepState } from "./simulationEngine";

export function AnimatedDemandChart({
  result,
  simState,
}: {
  result: OptimizationResult;
  simState: SimulationStepState;
}) {
  const [showBackground, setShowBackground] = useState(false);

  const { chartData, origPeakPt, optPeakPt } = useMemo(() => {
    let maxOrig = -1;
    let maxOrigHr = "00:00";
    let maxOpt = -1;
    let maxOptHr = "00:00";

    const rows = result.timestamps.slice(0, 24).map((ts, idx) => {
      const hour = formatShortHour(ts);
      const origMw = Number(((result.original_total_kw[idx] ?? 0) / 1000).toFixed(2));
      const curMw = Number(((simState.currentTotalKw[idx] ?? 0) / 1000).toFixed(2));
      const optMw = Number(((result.optimized_total_kw[idx] ?? 0) / 1000).toFixed(2));
      const bgMw = Number(((result.background_demand_kw[idx] ?? 0) / 1000).toFixed(2));

      if (origMw > maxOrig) {
        maxOrig = origMw;
        maxOrigHr = hour;
      }
      if (optMw > maxOpt) {
        maxOpt = optMw;
        maxOptHr = hour;
      }

      return {
        hour,
        original_mw: origMw,
        current_mw: curMw,
        optimized_mw: optMw,
        background_mw: bgMw,
      };
    });

    return {
      chartData: rows,
      origPeakPt: { hour: maxOrigHr, mw: maxOrig },
      optPeakPt: { hour: maxOptHr, mw: maxOpt },
    };
  }, [result, simState.currentTotalKw]);

  const capacityMw =
    result.diagnostics.hard_capacity_kw !== null
      ? result.diagnostics.hard_capacity_kw / 1000
      : null;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900">
            Animated 24-Hour Electricity Demand Transition (MW)
          </h3>
          <p className="text-xs text-slate-600">
            Blue solid curve moves smoothly from Original (red dashed) to Final Optimized (green) as
            device groups shift.
          </p>
        </div>

        <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700">
          <input
            type="checkbox"
            checked={showBackground}
            onChange={(e) => setShowBackground(e.target.checked)}
            className="rounded border-slate-300"
          />
          Show Fixed Background
        </label>
      </div>

      <div className="mt-3 h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData} margin={{ top: 12, right: 16, left: 8, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
            <YAxis
              domain={[0, "auto"]}
              tick={{ fontSize: 11 }}
              tickFormatter={(v: number) => `${v.toFixed(0)} MW`}
              width={62}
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
              name="Original Demand"
              stroke="#ea580c"
              strokeDasharray="5 4"
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
            <Line
              type="monotone"
              dataKey="optimized_mw"
              name="Final Optimized Target"
              stroke="#059669"
              strokeDasharray="3 3"
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
            <Line
              type="monotone"
              dataKey="current_mw"
              name="Current Animated Demand"
              stroke="#0284c7"
              strokeWidth={3}
              dot={false}
              isAnimationActive={false}
            />
            {showBackground && (
              <Line
                type="monotone"
                dataKey="background_mw"
                name="Fixed Background"
                stroke="#64748b"
                strokeWidth={1.5}
                dot={false}
                isAnimationActive={false}
              />
            )}
            {capacityMw !== null && (
              <ReferenceLine
                y={capacityMw}
                stroke="#dc2626"
                strokeDasharray="4 4"
                label={{
                  value: `Grid Limit (${capacityMw.toFixed(1)} MW)`,
                  position: "insideTopRight",
                  fill: "#dc2626",
                  fontSize: 11,
                }}
              />
            )}
            <ReferenceDot
              x={origPeakPt.hour}
              y={origPeakPt.mw}
              r={5}
              fill="#ea580c"
              stroke="#ffffff"
              strokeWidth={2}
            />
            <ReferenceDot
              x={optPeakPt.hour}
              y={optPeakPt.mw}
              r={5}
              fill="#059669"
              stroke="#ffffff"
              strokeWidth={2}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
