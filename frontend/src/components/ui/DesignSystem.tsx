import { ChevronDown, type LucideIcon } from "lucide-react";
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode } from "react";

export const BTN_PRIMARY =
  "inline-flex h-[40px] items-center justify-center gap-2 rounded-lg bg-[#0A3D6B] px-4 text-[13px] font-medium text-white shadow-[0_1px_2px_rgba(10,61,107,0.18)] transition-all duration-150 hover:-translate-y-[0.5px] hover:bg-[#082F54] hover:shadow-[0_4px_12px_rgba(10,61,107,0.22)] active:translate-y-0 active:scale-[0.985] disabled:cursor-not-allowed disabled:opacity-45";

export const BTN_SECONDARY =
  "inline-flex h-[40px] items-center justify-center gap-2 rounded-lg border border-[#E2E8F0] bg-white px-4 text-[13px] font-medium text-[#334155] transition-all duration-150 hover:-translate-y-[0.5px] hover:border-[#CBD5E1] hover:bg-[#F8FAFC] hover:text-[#0F172A] hover:shadow-[0_2px_6px_rgba(15,23,42,0.05)] active:translate-y-0 active:scale-[0.985] disabled:cursor-not-allowed disabled:opacity-45";

export const INPUT_CLS =
  "h-[40px] w-full rounded-lg border border-[#E2E8F0] bg-white px-3 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] transition-colors duration-150 focus:border-[#0A3D6B] focus:outline-none";

export function PrimaryButton({
  children,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={`${BTN_PRIMARY} ${className}`} {...props}>
      {children}
    </button>
  );
}

export function SecondaryButton({
  children,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={`${BTN_SECONDARY} ${className}`} {...props}>
      {children}
    </button>
  );
}

export function SecondaryLink({
  children,
  className = "",
  ...props
}: AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a className={`${BTN_SECONDARY} ${className}`} {...props}>
      {children}
    </a>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 pb-1">
      <div className="min-w-0">
        <h1 className="text-[24px] font-bold leading-tight tracking-[-0.02em] text-[#0F172A]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-1 text-[13.5px] leading-relaxed text-[#64748B]">{subtitle}</p>
        )}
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
      className={`rounded-xl border border-[#E2E8F0] bg-white p-5 shadow-[0_1px_3px_rgba(15,23,42,0.03)] transition-shadow duration-200 hover:shadow-[0_4px_14px_rgba(15,23,42,0.05)] ${className}`}
    >
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            {title && (
              <h2 className="text-[16px] font-semibold leading-snug tracking-[-0.01em] text-[#0F172A]">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="mt-0.5 text-[12.5px] leading-relaxed text-[#64748B]">{subtitle}</p>
            )}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export type MetricTone = "neutral" | "success" | "warning" | "critical" | "primary";

const TONE_ICON_COLOR: Record<MetricTone, string> = {
  neutral: "text-[#0A3D6B]",
  primary: "text-[#0A3D6B]",
  success: "text-[#16A34A]",
  warning: "text-[#D97706]",
  critical: "text-[#DC2626]",
};

const TONE_VALUE: Record<MetricTone, string> = {
  neutral: "text-[#0F172A]",
  primary: "text-[#0A3D6B]",
  success: "text-[#15803D]",
  warning: "text-[#B45309]",
  critical: "text-[#DC2626]",
};

export function MetricCard({
  label,
  value,
  subtext,
  icon: Icon,
  badge,
  tone = "neutral",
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
    <div className="flex h-full flex-col justify-between rounded-xl border border-[#E2E8F0] bg-white px-5 py-4 shadow-[0_1px_3px_rgba(15,23,42,0.03)] transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[0_6px_16px_rgba(10,61,107,0.07)]">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12.5px] font-medium text-[#64748B]">{label}</span>
        <div className="flex shrink-0 items-center gap-1.5">
          {badge}
          {Icon && (
            <Icon className={`h-4 w-4 ${TONE_ICON_COLOR[tone]}`} strokeWidth={2} aria-hidden="true" />
          )}
        </div>
      </div>
      <p
        className={`mt-2.5 text-[26px] font-bold leading-tight tracking-[-0.025em] tabular-nums ${TONE_VALUE[tone]}`}
      >
        {value}
      </p>
      {subtext && <p className="mt-1.5 text-[12px] leading-snug text-[#64748B]">{subtext}</p>}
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
      className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4"
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-[13.5px] font-semibold text-[#0F172A]">
        <span>{title}</span>
        <span className="flex items-center gap-2 text-[12px] font-normal text-[#64748B]">
          {summaryHint}
          <ChevronDown className="h-4 w-4 text-[#64748B]" aria-hidden="true" />
        </span>
      </summary>
      <div className="mt-3.5 border-t border-[#E2E8F0] pt-3.5">{children}</div>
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
    success: "border-[#BBF7D0] bg-[#F0FDF4] text-[#15803D]",
    warning: "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]",
    critical: "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]",
    neutral: "border-[#E2E8F0] bg-[#F8FAFC] text-[#334155]",
  };
  const dot: Record<typeof tone, string> = {
    success: "bg-[#16A34A]",
    warning: "bg-[#D97706]",
    critical: "bg-[#DC2626]",
    neutral: "bg-[#64748B]",
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11.5px] font-medium ${styles[tone]}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dot[tone]}`} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

export function Card({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <SectionCard className={className}>{children}</SectionCard>;
}

export function SectionHeader({
  title,
  subtitle,
}: {
  title: string;
  subtitle?: string;
}) {
  return (
    <div>
      <h2 className="text-[16px] font-semibold leading-snug tracking-[-0.01em] text-[#0F172A]">
        {title}
      </h2>
      {subtitle && <p className="mt-0.5 text-[12.5px] text-[#64748B]">{subtitle}</p>}
    </div>
  );
}

export function MetricStrip({
  items,
}: {
  items: Array<{
    label: string;
    value: string;
    rightNote?: string;
    tone?: "neutral" | "primary" | "success" | "warning" | "critical";
  }>;
}) {
  return (
    <div
      className={`grid grid-cols-1 divide-y divide-[#E2E8F0] overflow-hidden rounded-xl border border-[#E2E8F0] bg-white shadow-[0_1px_3px_rgba(15,23,42,0.03)] sm:divide-x sm:divide-y-0 ${
        items.length === 4 ? "sm:grid-cols-2 lg:grid-cols-4" : "sm:grid-cols-3"
      }`}
    >
      {items.map((item) => {
        const valColor =
          item.tone === "success"
            ? "text-[#16A34A]"
            : item.tone === "primary"
            ? "text-[#0A3D6B]"
            : item.tone === "warning"
            ? "text-[#B45309]"
            : item.tone === "critical"
            ? "text-[#DC2626]"
            : "text-[#0F172A]";
        return (
          <div key={item.label} className="px-5 py-4 transition-colors duration-150 hover:bg-[#F8FAFC]/60">
            <div className="text-[12px] font-medium text-[#64748B]">{item.label}</div>
            <div className="mt-2 flex items-baseline justify-between gap-2">
              <span
                className={`font-mono-num text-[24px] font-bold leading-tight tracking-[-0.025em] ${valColor}`}
              >
                {item.value}
              </span>
              {item.rightNote && (
                <span
                  className={`font-mono-num text-[12px] font-medium ${
                    item.tone === "success" ? "text-[#16A34A]" : "text-[#64748B]"
                  }`}
                >
                  {item.rightNote}
                </span>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function KpiCard({
  label,
  value,
  subtext,
  icon,
  tone = "default",
}: {
  label: string;
  value: string;
  subtext?: string;
  icon?: LucideIcon;
  tone?: "default" | "success" | "danger" | "warning" | "primary";
}) {
  const mapped: MetricTone =
    tone === "danger" ? "critical" : tone === "default" ? "neutral" : tone;
  return (
    <MetricCard
      label={label}
      value={value}
      subtext={subtext}
      icon={icon}
      tone={mapped}
    />
  );
}
