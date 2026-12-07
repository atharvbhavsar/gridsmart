import {
  Car,
  Droplets,
  Fan,
  Lightbulb,
  PlugZap,
  Snowflake,
  UtensilsCrossed,
  WashingMachine,
  Wifi,
} from "lucide-react";

export function ApplianceIcon({
  name,
  category,
  active = false,
  size = "md",
}: {
  name: string;
  category?: string;
  active?: boolean;
  size?: "sm" | "md" | "lg";
}) {
  const key = `${category ?? ""} ${name}`.toLowerCase();

  let Icon = PlugZap;
  let styleCls = "bg-slate-100 border-slate-200 text-slate-700";

  if (key.includes("ev") || key.includes("charger") || key.includes("vehicle")) {
    Icon = Car;
    styleCls = "bg-sky-50 border-sky-200 text-sky-700";
  } else if (key.includes("wash")) {
    Icon = WashingMachine;
    styleCls = "bg-indigo-50 border-indigo-200 text-indigo-700";
  } else if (key.includes("water") || key.includes("heater") || key.includes("geyser")) {
    Icon = Droplets;
    styleCls = "bg-amber-50 border-amber-200 text-amber-700";
  } else if (key.includes("dish")) {
    Icon = UtensilsCrossed;
    styleCls = "bg-teal-50 border-teal-200 text-teal-700";
  } else if (key.includes("fridge") || key.includes("refrigerator") || key.includes("air") || key.includes("ac")) {
    Icon = Snowflake;
    styleCls = "bg-cyan-50 border-cyan-200 text-cyan-700";
  } else if (key.includes("light") || key.includes("led")) {
    Icon = Lightbulb;
    styleCls = "bg-yellow-50 border-yellow-200 text-yellow-700";
  } else if (key.includes("fan")) {
    Icon = Fan;
    styleCls = "bg-slate-100 border-slate-200 text-slate-700";
  } else if (key.includes("wi-fi") || key.includes("wifi") || key.includes("router")) {
    Icon = Wifi;
    styleCls = "bg-violet-50 border-violet-200 text-violet-700";
  }

  const boxCls =
    size === "sm"
      ? "h-6 w-6 rounded-md"
      : size === "lg"
      ? "h-10 w-10 rounded-xl"
      : "h-8 w-8 rounded-lg";
  const iconCls = size === "sm" ? "h-3.5 w-3.5" : size === "lg" ? "h-5 w-5" : "h-4 w-4";

  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center border shadow-xs transition-colors ${boxCls} ${
        active ? "bg-emerald-100 border-emerald-400 text-emerald-800" : styleCls
      }`}
      aria-hidden="true"
    >
      <Icon className={iconCls} />
    </span>
  );
}
