import { ChevronDown, type LucideIcon } from "lucide-react";
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode } from "react";

export const BTN_PRIMARY =
  "inline-flex h-[42px] items-center justify-center gap-2 rounded-[8px] bg-[#0369A1] px-4 text-[14px] font-semibold text-white transition-colors duration-150 hover:bg-[#075985] disabled:cursor-not-allowed disabled:opacity-50";

export const BTN_SECONDARY =
  "inline-flex h-[42px] items-center justify-center gap-2 rounded-[8px] border border-[#E2E8F0] bg-white px-4 text-[14px] font-semibold text-[#334155] transition-colors duration-150 hover:bg-[#F4F7FB] hover:text-[#0F172A] disabled:cursor-not-allowed disabled:opacity-50";

export const INPUT_CLS =
  "h-[42px] w-full rounded-[8px] border border-[#E2E8F0] bg-white px-3 text-[14px] text-[#0F172A] placeholder:text-[#94A3B8] transition-colors duration-150 focus:border-[#0369A1] focus:outline-none";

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
    <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#E2E8F0] pb-4">
      <div className="min-w-0">
        <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.015em] text-[#0F172A]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-1 text-[14px] leading-normal text-[#64748B]">{subtitle}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-3">{actions}</div>}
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
      className={`rounded-[10px] border border-[#E2E8F0] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] ${className}`}
    >
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            {title && (
              <h2 className="text-[18px] font-semibold leading-snug text-[#0F172A]">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="mt-0.5 text-[12px] leading-relaxed text-[#64748B]">{subtitle}</p>
            )}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-3">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export type MetricTone = "neutral" | "success" | "warning" | "critical" | "primary";

const TONE_CARD: Record<MetricTone, string> = {
  neutral: "border-[#E2E8F0] bg-white",
  primary: "border-[#BAE6FD] bg-white",
  success: "border-[#A7F3D0] bg-white",
  warning: "border-[#FDE68A] bg-white",
  critical: "border-[#FECACA] bg-white",
};

const TONE_ICON_BG: Record<MetricTone, string> = {
  neutral: "bg-[#F4F7FB] text-[#64748B]",
  primary: "bg-[#E0F2FE] text-[#075985]",
  success: "bg-[#ECFDF5] text-[#059669]",
  warning: "bg-[#FFFBEB] text-[#D97706]",
  critical: "bg-[#FEF2F2] text-[#DC2626]",
};

const TONE_VALUE: Record<MetricTone, string> = {
  neutral: "text-[#0F172A]",
  primary: "text-[#075985]",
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
    <div
      className={`flex h-full flex-col justify-between rounded-[10px] border p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] ${TONE_CARD[tone]}`}
    >
      <div className="flex items-start justify-between gap-2">
        <span className="text-[14px] font-medium text-[#64748B]">{label}</span>
        <div className="flex shrink-0 items-center gap-1.5">
          {badge}
          {Icon && (
            <span
              className={`inline-flex h-8 w-8 items-center justify-center rounded-[8px] ${TONE_ICON_BG[tone]}`}
              aria-hidden="true"
            >
              <Icon className="h-[18px] w-[18px]" strokeWidth={1.85} />
            </span>
          )}
        </div>
      </div>
      <p
        className={`mt-2 text-[30px] font-semibold leading-tight tracking-[-0.02em] tabular-nums ${TONE_VALUE[tone]}`}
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
      <h2 className="text-[18px] font-semibold leading-snug text-[#0F172A]">{title}</h2>
      {subtitle && <p className="mt-1 text-[13px] text-[#64748B]">{subtitle}</p>}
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
