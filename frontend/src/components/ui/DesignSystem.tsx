import { ChevronDown, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#E2E8F0] pb-5">
      <div>
        <h1 className="text-[26px] font-semibold leading-tight tracking-tight text-[#0F172A] sm:text-[28px]">
          {title}
        </h1>
        <p className="mt-1.5 text-[14px] leading-relaxed text-[#64748B]">{subtitle}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
    </div>
  );
}

export function SectionCard({
  title,
  subtitle,
  actions,
  children,
  className = "",
  ariaLabel,
}: {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  ariaLabel?: string;
}) {
  return (
    <section
      aria-label={ariaLabel ?? title}
      className={`rounded-[10px] border border-[#E2E8F0] bg-white p-5 sm:p-6 ${className}`}
    >
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && (
              <h2 className="text-[18px] font-semibold leading-snug text-[#0F172A] sm:text-[20px]">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="mt-1 text-[13px] leading-relaxed text-[#64748B]">{subtitle}</p>
            )}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export type MetricTone = "neutral" | "success" | "warning" | "critical" | "primary";

const TONE_CARD: Record<MetricTone, string> = {
  neutral: "border-[#E2E8F0] bg-white",
  primary: "border-[#BFDBFE] bg-[#EFF6FF]",
  success: "border-[#A7F3D0] bg-[#ECFDF5]",
  warning: "border-[#FDE68A] bg-[#FFFBEB]",
  critical: "border-[#FECACA] bg-[#FEF2F2]",
};

const TONE_VALUE: Record<MetricTone, string> = {
  neutral: "text-[#0F172A]",
  primary: "text-[#1E40AF]",
  success: "text-[#059669]",
  warning: "text-[#D97706]",
  critical: "text-[#DC2626]",
};

export function MetricCard({
  label,
  value,
  subtext,
  icon: Icon,
  badge,
  tone = "neutral",
  large = false,
}: {
  label: string;
  value: string;
  subtext?: string;
  icon?: LucideIcon;
  badge?: ReactNode;
  tone?: MetricTone;
  large?: boolean;
}) {
  return (
    <div className={`rounded-[10px] border p-5 ${TONE_CARD[tone]}`}>
      <div className="flex items-start justify-between gap-2">
        <span className="text-[12px] font-medium uppercase tracking-wide text-[#64748B]">
          {label}
        </span>
        <div className="flex items-center gap-1.5">
          {badge}
          {Icon && <Icon className="h-4 w-4 text-[#64748B]" aria-hidden="true" />}
        </div>
      </div>
      <p
        className={`mt-2.5 font-semibold tracking-tight ${TONE_VALUE[tone]} ${
          large ? "text-[32px] sm:text-[36px]" : "text-[26px] sm:text-[30px]"
        }`}
      >
        {value}
      </p>
      {subtext && <p className="mt-1 text-[12px] text-[#64748B]">{subtext}</p>}
    </div>
  );
}

export function CollapsibleSection({
  title,
  summaryHint,
  defaultOpen = false,
  children,
}: {
  title: string;
  summaryHint?: string;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <details
      open={defaultOpen}
      className="rounded-[10px] border border-[#E2E8F0] bg-[#F8FAFC] p-4"
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-[14px] font-semibold text-[#0F172A]">
        <span>{title}</span>
        <span className="flex items-center gap-2 text-[12px] font-normal text-[#64748B]">
          {summaryHint}
          <ChevronDown className="h-4 w-4 text-[#64748B]" aria-hidden="true" />
        </span>
      </summary>
      <div className="mt-4 border-t border-[#E2E8F0] pt-4">{children}</div>
    </details>
  );
}

export function StatusIndicator({
  tone,
  label,
}: {
  tone: "success" | "warning" | "critical" | "neutral";
  label: string;
}) {
  const styles: Record<typeof tone, string> = {
    success: "border-[#A7F3D0] bg-[#ECFDF5] text-[#059669]",
    warning: "border-[#FDE68A] bg-[#FFFBEB] text-[#D97706]",
    critical: "border-[#FECACA] bg-[#FEF2F2] text-[#DC2626]",
    neutral: "border-[#E2E8F0] bg-[#F8FAFC] text-[#334155]",
  };
  const dot: Record<typeof tone, string> = {
    success: "bg-[#059669]",
    warning: "bg-[#D97706]",
    critical: "bg-[#DC2626]",
    neutral: "bg-[#64748B]",
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[12px] font-medium ${styles[tone]}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dot[tone]}`} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
