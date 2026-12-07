import { AlertTriangle, CheckCircle2 } from "lucide-react";
import type { OptimizationResult } from "../../types/api";
import { formatMw, formatMwh } from "../../utils/formatting";
import type { SimulationStepState } from "./simulationEngine";

export function SimulationMetrics({
  simState,
  result,
}: {
  simState: SimulationStepState;
  result: OptimizationResult;
}) {
  const peakIncreased = simState.currentReductionKw < -1e-6;

  return (
    <div className="space-y-3">
      <div aria-label="Live simulation KPIs" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7">
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Original Peak
          </p>
          <p className="mt-1 text-lg font-bold text-slate-900">
            {formatMw(simState.originalPeakKw)}
          </p>
        </div>

        <div className="rounded-lg border border-sky-200 bg-sky-50/70 p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-sky-800">
            Current Peak
          </p>
          <p className="mt-1 text-lg font-bold text-sky-950">
            {formatMw(simState.currentPeakKw)}
          </p>
        </div>

        <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-emerald-800">
            Final Optimized Peak
          </p>
          <p className="mt-1 text-lg font-bold text-emerald-950">
            {formatMw(simState.finalOptimizedPeakKw)}
          </p>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Current Reduction
          </p>
          <p
            className={`mt-1 text-lg font-bold ${
              peakIncreased ? "text-amber-700" : "text-emerald-800"
            }`}
          >
            {formatMw(simState.currentReductionKw)}
          </p>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Current Reduction %
          </p>
          <p
            className={`mt-1 text-lg font-bold ${
              peakIncreased ? "text-amber-700" : "text-emerald-800"
            }`}
          >
            {simState.currentReductionPct.toFixed(2)}%
          </p>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Groups Processed
          </p>
          <p className="mt-1 text-lg font-bold text-slate-900">
            {simState.completedSteps} / {simState.totalSteps}
          </p>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Total Daily Energy
          </p>
          <p className="mt-1 text-lg font-bold text-slate-900">
            {formatMwh(simState.totalDailyEnergyKwh)}
          </p>
        </div>
      </div>

      {simState.isTransitionState && (
        <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-950">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" aria-hidden="true" />
          <span>
            <strong>Intermediate Explanatory Transition:</strong> Only some device groups have moved
            so far. Intermediate states may temporarily shift peak upward or exceed shared grid
            capacity until all remaining groups complete their move.
          </span>
        </div>
      )}

      {simState.isFinalState && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-950">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
          <span>
            <strong>Final Schedule Verified:</strong> All {simState.totalSteps} device groups match
            the backend MILP output (
            {result.flexible_energy_preserved ? "100% energy conserved" : "energy check"},
            {result.is_valid_schedule ? " 0 constraint violations" : " validation issue"}).
          </span>
        </div>
      )}
    </div>
  );
}
