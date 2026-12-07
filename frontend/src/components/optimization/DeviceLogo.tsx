import { Car, Droplets, PlugZap, WashingMachine, Waves } from "lucide-react";
import type { DeviceCategoryKey } from "./optimizationUtils";

const LOGO_STYLES: Record<
  DeviceCategoryKey,
  { bg: string; activeBg: string; border: string; iconColor: string }
> = {
  ev_charger: {
    bg: "bg-sky-50",
    activeBg: "bg-emerald-100",
    border: "border-sky-200",
    iconColor: "text-sky-700",
  },
  washing_machine: {
    bg: "bg-indigo-50",
    activeBg: "bg-emerald-100",
    border: "border-indigo-200",
    iconColor: "text-indigo-700",
  },
  water_heater: {
    bg: "bg-amber-50",
    activeBg: "bg-emerald-100",
    border: "border-amber-200",
    iconColor: "text-amber-700",
  },
  water_pump: {
    bg: "bg-teal-50",
    activeBg: "bg-emerald-100",
    border: "border-teal-200",
    iconColor: "text-teal-700",
  },
  other: {
    bg: "bg-slate-100",
    activeBg: "bg-emerald-100",
    border: "border-slate-200",
    iconColor: "text-slate-700",
  },
};

export function DeviceLogo({
  category,
  active = false,
  size = "md",
}: {
  category: DeviceCategoryKey;
  active?: boolean;
  size?: "sm" | "md" | "lg";
}) {
  const style = LOGO_STYLES[category];
  const boxCls =
    size === "sm"
      ? "h-7 w-7 rounded-lg"
      : size === "lg"
      ? "h-11 w-11 rounded-xl"
      : "h-9 w-9 rounded-lg";
  const iconCls = size === "sm" ? "h-4 w-4" : size === "lg" ? "h-6 w-6" : "h-5 w-5";

  const IconComponent =
    category === "ev_charger"
      ? Car
      : category === "washing_machine"
      ? WashingMachine
      : category === "water_heater"
      ? Droplets
      : category === "water_pump"
      ? Waves
      : PlugZap;

  return (
    <span
      className={`relative inline-flex shrink-0 items-center justify-center border shadow-sm transition-colors ${boxCls} ${
        active
          ? `${style.activeBg} border-emerald-400 text-emerald-800`
          : `${style.bg} ${style.border} ${style.iconColor}`
      }`}
      aria-hidden="true"
    >
      <IconComponent className={iconCls} />
      {active && (
        <span className="absolute -right-1 -top-1 flex h-2.5 w-2.5">
          <span className="motion-safe:animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
          <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-emerald-600" />
        </span>
      )}
    </span>
  );
}
