import type { VirtualMeterReading } from "../../api/finalClient";

export function DigitalSmartMeter({
  meter,
  hasRecommendation = false,
  onClick,
}: {
  meter: VirtualMeterReading;
  hasRecommendation?: boolean;
  onClick: () => void;
}) {
  // Pulse LED blink period scales inversely with active power (faster at higher kW)
  const pulseSec = Math.max(0.28, Math.min(2.4, 1.8 / Math.max(0.25, meter.power_kw))).toFixed(2);

  const casingRing = meter.is_surge_contributor
    ? "border-[#DC2626] ring-2 ring-[#FECACA]"
    : hasRecommendation
      ? "border-[#059669] ring-1 ring-[#A7F3D0]"
      : "border-[#CBD5E1] hover:border-[#0A3D6B]";

  return (
    <button
      type="button"
      onClick={onClick}
      className={`group relative flex w-full flex-col overflow-hidden rounded-lg border bg-gradient-to-b from-[#F8FAFC] to-[#E2E8F0] p-2 text-left shadow-sm transition-all duration-150 hover:-translate-y-0.5 hover:shadow-md ${casingRing}`}
      title={`Flat ${meter.flat_number} · ${meter.meter_id} · ${meter.power_kw.toFixed(2)} kW`}
    >
      {/* Top Mounting Lug & Nameplate */}
      <div className="flex items-center justify-between gap-1 border-b border-[#CBD5E1] pb-1">
        <div className="flex items-center gap-1">
          <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
            <circle cx="5" cy="5" r="4" fill="#94A3B8" stroke="#64748B" strokeWidth="1" />
            <line x1="2.5" y1="5" x2="7.5" y2="5" stroke="#334155" strokeWidth="1" />
          </svg>
          <span className="text-[11px] font-bold tracking-tight text-[#0F172A]">
            Flat {meter.flat_number}
          </span>
        </div>
        <span className="rounded bg-[#0A3D6B]/10 px-1 py-0.5 font-mono text-[9px] font-semibold text-[#0A3D6B]">
          {meter.meter_id}
        </span>
      </div>

      {/* Backlit Digital LCD Screen */}
      <div className="mt-1.5 rounded border border-[#334155] bg-[#0B192C] px-2 py-1.5 font-mono shadow-inner">
        <div className="flex items-center justify-between text-[8.5px] uppercase tracking-wider text-[#94A3B8]">
          <span>VIRTUAL</span>
          <span>{meter.voltage_v.toFixed(0)}V · {meter.frequency_hz.toFixed(1)}Hz</span>
        </div>
        <div className="mt-0.5 flex items-baseline justify-between">
          <span
            className={`text-[15px] font-bold leading-none tabular-nums ${
              meter.is_surge_contributor ? "text-[#FCA5A5]" : "text-[#34D399]"
            }`}
          >
            {meter.power_kw.toFixed(2)}
          </span>
          <span className="text-[10px] font-semibold text-[#94A3B8]">kW</span>
        </div>
        <div className="mt-1 flex items-center justify-between border-t border-[#1E293B] pt-1 text-[9.5px] tabular-nums text-[#38BDF8]">
          <span>{meter.cumulative_kwh.toFixed(1)} kWh</span>
          <span>{meter.current_a.toFixed(1)}A</span>
        </div>
      </div>

      {/* Status & Blinking Pulse LEDs */}
      <div className="mt-1.5 flex items-center justify-between px-0.5 text-[8.5px] font-medium text-[#475569]">
        <span className="inline-flex items-center gap-1">
          <span className="inline-block h-2 w-2 rounded-full bg-[#10B981]" aria-hidden="true" />
          PWR
        </span>
        <span className="inline-flex items-center gap-1">
          <span
            className="inline-block h-2 w-2 animate-pulse rounded-full bg-[#EF4444]"
            style={{ animationDuration: `${pulseSec}s` }}
            aria-hidden="true"
          />
          1000 imp/kWh
        </span>
      </div>

      {/* Lower Ribbed Terminal Cover with Brass Screws */}
      <div className="mt-1.5 flex items-center justify-between rounded-sm border border-[#94A3B8]/60 bg-[#CBD5E1]/70 px-2 py-1">
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          <circle cx="5" cy="5" r="3.8" fill="#D97706" stroke="#92400E" strokeWidth="0.8" />
          <line x1="2.8" y1="3.5" x2="7.2" y2="6.5" stroke="#451A03" strokeWidth="1" />
        </svg>
        <span className="font-mono text-[8px] font-semibold tracking-widest text-[#334155]">
          PF {meter.power_factor.toFixed(2)}
        </span>
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          <circle cx="5" cy="5" r="3.8" fill="#D97706" stroke="#92400E" strokeWidth="0.8" />
          <line x1="2.8" y1="6.5" x2="7.2" y2="3.5" stroke="#451A03" strokeWidth="1" />
        </svg>
      </div>
    </button>
  );
}
