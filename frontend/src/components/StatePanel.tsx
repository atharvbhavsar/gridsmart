import { AlertCircle, Inbox } from "lucide-react";
import { BrandedLoader } from "./ui/BrandedLoader";

export function LoadingState({ label = "Loading data..." }: { label?: string }) {
  return <BrandedLoader label={label} />;
}

export function ErrorBanner({
  title = "Unable to complete request",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] p-4 text-[14px] text-[#991B1B]"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#DC2626]" aria-hidden="true" />
        <div>
          <p className="font-semibold text-[#0F172A]">{title}</p>
          <p className="mt-0.5 text-[13px] text-[#7F1D1D]">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="h-9 rounded-[7px] border border-[#FCA5A5] bg-white px-3.5 text-[13px] font-medium text-[#DC2626] transition-colors duration-150 hover:bg-[#FEF2F2]"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, description }: { title: string; description: string }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-white p-8 text-center">
      <Inbox className="h-6 w-6 text-slate-400" aria-hidden="true" />
      <p className="mt-2 text-sm font-semibold text-slate-800">{title}</p>
      <p className="mt-1 max-w-md text-xs text-slate-600">{description}</p>
    </div>
  );
}

export function KpiCard({
  label,
  value,
  subtext,
  badge,
}: {
  label: string;
  value: string;
  subtext?: string;
  badge?: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
        {badge}
      </div>
      <p className="mt-2 text-2xl font-bold tracking-tight text-slate-900">{value}</p>
      {subtext && <p className="mt-1 text-xs text-slate-600">{subtext}</p>}
    </div>
  );
}
