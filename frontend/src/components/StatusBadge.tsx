import { AlertOctagon, AlertTriangle, CheckCircle2, HelpCircle, Info } from "lucide-react";
import type { OptimizationStatus, RiskLevel } from "../types/api";
import { riskLabelText, solverStatusLabelText } from "../utils/formatting";

export function RiskBadge({ risk, isSimulated }: { risk: RiskLevel; isSimulated?: boolean }) {
  const styles: Record<RiskLevel, string> = {
    normal: "bg-emerald-50 text-emerald-800 border-emerald-300",
    high: "bg-amber-50 text-amber-900 border-amber-300",
    critical: "bg-orange-50 text-orange-900 border-orange-400",
    overload: "bg-rose-50 text-rose-900 border-rose-400",
    unknown_capacity: "bg-slate-100 text-slate-700 border-slate-300",
  };

  const icons: Record<RiskLevel, JSX.Element> = {
    normal: <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    high: <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    critical: <AlertOctagon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    overload: <AlertOctagon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    unknown_capacity: <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${styles[risk]}`}
    >
      {icons[risk]}
      <span>
        {riskLabelText(risk)}
        {isSimulated && risk !== "unknown_capacity" ? " (SIM)" : ""}
      </span>
    </span>
  );
}

export function SolverStatusBadge({ status }: { status: OptimizationStatus }) {
  const styles: Record<OptimizationStatus, string> = {
    optimal: "bg-emerald-50 text-emerald-800 border-emerald-300",
    feasible: "bg-sky-50 text-sky-900 border-sky-300",
    infeasible: "bg-rose-50 text-rose-900 border-rose-400",
    unbounded: "bg-rose-50 text-rose-900 border-rose-400",
    timeout: "bg-amber-50 text-amber-900 border-amber-300",
    error: "bg-rose-50 text-rose-900 border-rose-400",
  };

  const icon =
    status === "optimal" || status === "feasible" ? (
      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
    ) : (
      <AlertOctagon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
    );

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${styles[status]}`}
    >
      {icon}
      <span>{solverStatusLabelText(status)}</span>
    </span>
  );
}

export type ProvenanceKind = "actual" | "forecast" | "simulated" | "optimized";

export function ProvenanceTag({ kind }: { kind: ProvenanceKind }) {
  const meta: Record<ProvenanceKind, { label: string; cls: string }> = {
    actual: {
      label: "Historical Actual Observation",
      cls: "bg-slate-100 text-slate-800 border-slate-300",
    },
    forecast: {
      label: "Model Forecast (Historical Replay)",
      cls: "bg-sky-50 text-sky-900 border-sky-300",
    },
    simulated: {
      label: "Simulated Assumption",
      cls: "bg-amber-50 text-amber-900 border-amber-300",
    },
    optimized: {
      label: "MILP Optimized (Simulated)",
      cls: "bg-emerald-50 text-emerald-900 border-emerald-300",
    },
  };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium ${meta[kind].cls}`}
    >
      <Info className="h-3 w-3 shrink-0" aria-hidden="true" />
      {meta[kind].label}
    </span>
  );
}
