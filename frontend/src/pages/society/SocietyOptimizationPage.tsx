import { useEffect, useMemo, useState } from "react";
import {
  Bell,
  CheckCircle2,
  IndianRupee,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SkipForward,
  Sliders,
  Zap,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  societyApi,
  type SocietyOptimizationResponse,
} from "../../api/societyClient";
import { Card, KpiCard, PageHeader, SectionHeader } from "../../components/ui/DesignSystem";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";

const ALL_BUILDINGS = ["BLD_A", "BLD_B", "BLD_C", "BLD_D"];
const ALL_CATEGORIES = ["Washing Machine", "Geyser", "EV Charger", "Dishwasher"];

export function SocietyOptimizationPage() {
  const [forecastDate, setForecastDate] = useState("2026-05-15");
  const [mode, setMode] = useState<"balanced" | "peak" | "cost">("balanced");
  const [selectedBuildings, setSelectedBuildings] = useState<string[]>(ALL_BUILDINGS);
  const [selectedCategories, setSelectedCategories] = useState<string[]>(ALL_CATEGORIES);
  const [gridCapKw, setGridCapKw] = useState<string>("480");
  const [result, setResult] = useState<SocietyOptimizationResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Animation state
  const [animStep, setAnimStep] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [speed, setSpeed] = useState<0.5 | 1 | 2>(1);
  const [animFilterBld, setAnimFilterBld] = useState("ALL");
  const [recFilter, setRecFilter] = useState("shifted");

  const runOptimization = async () => {
    setLoading(true);
    setError(null);
    setIsPlaying(false);
    try {
      const res = await societyApi.optimize({
        forecast_date: forecastDate,
        mode,
        allowed_buildings: selectedBuildings,
        allowed_categories: selectedCategories,
        grid_capacity_kw: gridCapKw ? Number(gridCapKw) : null,
      });
      setResult(res);
      setAnimStep(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Society optimization failed.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void runOptimization();
  }, []);

  // Group shifted appliances into manageable animation steps (batches of 12 devices)
  const shiftedBatches = useMemo(() => {
    if (!result) return [];
    const shifted = result.device_recommendations.filter(
      (r) => r.was_shifted && (animFilterBld === "ALL" || r.building_id === animFilterBld)
    );
    const batchSize = Math.max(1, Math.ceil(shifted.length / 18));
    const batches: Array<typeof shifted> = [];
    for (let i = 0; i < shifted.length; i += batchSize) {
      batches.push(shifted.slice(i, i + batchSize));
    }
    return batches;
  }, [result, animFilterBld]);

  const maxStep = shiftedBatches.length;

  useEffect(() => {
    if (!isPlaying || maxStep === 0) return;
    const ms = speed === 2 ? 450 : speed === 0.5 ? 1400 : 800;
    const timer = window.setInterval(() => {
      setAnimStep((prev) => {
        if (prev >= maxStep) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, ms);
    return () => window.clearInterval(timer);
  }, [isPlaying, speed, maxStep]);

  // Compute exact animated hourly society curve by applying shifted batches up to animStep
  const animState = useMemo(() => {
    if (!result) return null;
    const curLoad = [...result.original_total_kw];
    let processedDevices = 0;
    const movedIds = new Set<string>();

    for (let b = 0; b < Math.min(animStep, shiftedBatches.length); b++) {
      const batch = shiftedBatches[b] ?? [];
      for (const dev of batch) {
        movedIds.add(dev.request_id);
        processedDevices += 1;
        for (const s of dev.original_slots) {
          if (s >= 0 && s < 24) curLoad[s] = Math.max(0, (curLoad[s] ?? 0) - dev.power_kw);
        }
        for (const s of dev.recommended_slots) {
          if (s >= 0 && s < 24) curLoad[s] = (curLoad[s] ?? 0) + dev.power_kw;
        }
      }
    }

    // Ensure final frame when animFilterBld === "ALL" matches exact backend MILP array
    const isFinalAll = animFilterBld === "ALL" && animStep >= maxStep;
    const finalLine = isFinalAll ? result.optimized_total_kw : curLoad.map((v) => Number(v.toFixed(2)));
    const curPeak = Math.max(...finalLine);
    const curCost = finalLine.reduce(
      (acc, kw, h) => acc + kw * (result.tariff_rates_inr[h] ?? 7.2),
      0
    );

    const chartRows = result.hourly_timestamps.map((ts, h) => ({
      hour: ts.slice(11, 16),
      original_kw: result.original_total_kw[h],
      animated_kw: finalLine[h],
      optimized_kw: result.optimized_total_kw[h],
      tariff_inr: result.tariff_rates_inr[h],
    }));

    const latestBatch = animStep > 0 ? shiftedBatches[animStep - 1] ?? [] : [];
    return {
      chartRows,
      curPeak: Number(curPeak.toFixed(2)),
      curCost: Number(curCost.toFixed(2)),
      processedDevices,
      latestBatch,
    };
  }, [result, animStep, shiftedBatches, animFilterBld, maxStep]);

  const toggleItem = (list: string[], item: string, setter: (v: string[]) => void) => {
    if (list.includes(item)) {
      if (list.length > 1) setter(list.filter((x) => x !== item));
    } else {
      setter([...list, item]);
    }
  };

  const displayedRecs = useMemo(() => {
    if (!result) return [];
    return result.device_recommendations
      .filter((r) => (recFilter === "shifted" ? r.was_shifted : true))
      .slice(0, 80);
  }, [result, recFilter]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Energy Optimization — Coordinated 200-Flat MILP"
        subtitle="Jointly schedule flexible household appliances (Washing Machines, Geysers, EV Chargers, Dishwashers) across GreenView Residency."
      />

      {/* Step 1-5 Controls */}
      <Card>
        <SectionHeader
          title="1. Configure Society Optimization"
          subtitle="Select forecast date, objective (peak, tariff cost, or balanced), participating buildings, and flexible appliance categories."
        />
        <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">
              Step 1 · Forecast Date
            </label>
            <input
              type="date"
              value={forecastDate}
              min="2024-01-08"
              max="2026-06-01"
              onChange={(e) => setForecastDate(e.target.value)}
              className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-[13px]"
            />
          </div>

          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">
              Step 2 · Optimization Objective
            </label>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as "balanced" | "peak" | "cost")}
              className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-[13px]"
            >
              <option value="balanced">Balanced (Peak + ToU Cost)</option>
              <option value="peak">Minimize Peak Demand (kW)</option>
              <option value="cost">Minimize Electricity Cost (INR)</option>
            </select>
          </div>

          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">
              Society Grid Capacity (kW)
            </label>
            <input
              type="number"
              value={gridCapKw}
              onChange={(e) => setGridCapKw(e.target.value)}
              className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-[13px]"
            />
          </div>

          <div className="flex items-end">
            <button
              type="button"
              onClick={() => void runOptimization()}
              disabled={loading}
              className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#1D4ED8] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#1E40AF] disabled:opacity-60"
            >
              <Sliders className="h-4 w-4" />
              Run Society MILP Optimization
            </button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-6 text-[12px]">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-[#64748B]">Step 3 · Buildings:</span>
            {ALL_BUILDINGS.map((b) => (
              <button
                key={b}
                type="button"
                onClick={() => toggleItem(selectedBuildings, b, setSelectedBuildings)}
                className={`rounded-md border px-2.5 py-1 font-medium ${
                  selectedBuildings.includes(b)
                    ? "border-[#1D4ED8] bg-[#EFF6FF] text-[#1D4ED8]"
                    : "border-[#E2E8F0] bg-white text-[#64748B]"
                }`}
              >
                {b.replace("BLD_", "Building ")}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-[#64748B]">Step 4 · Categories:</span>
            {ALL_CATEGORIES.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => toggleItem(selectedCategories, c, setSelectedCategories)}
                className={`rounded-md border px-2.5 py-1 font-medium ${
                  selectedCategories.includes(c)
                    ? "border-[#1D4ED8] bg-[#EFF6FF] text-[#1D4ED8]"
                    : "border-[#E2E8F0] bg-white text-[#64748B]"
                }`}
              >
                {c}
              </button>
            ))}
          </div>
        </div>
      </Card>

      {error && <ErrorBanner title="Optimization error" message={error} />}
      {loading && <LoadingState label="Solving coordinated 200-flat MILP with HiGHS..." />}

      {result && animState && (
        <>
          {/* Results KPIs */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Original Society Peak"
              value={`${result.original_peak_kw.toFixed(1)} kW`}
              subtext={`Energy: ${result.total_energy_before_kwh.toLocaleString()} kWh`}
              icon={Zap}
            />
            <KpiCard
              label="Optimized Society Peak"
              value={`${result.optimized_peak_kw.toFixed(1)} kW`}
              subtext={`-${result.peak_reduction_kw.toFixed(1)} kW (${result.peak_reduction_pct.toFixed(2)}% reduction)`}
              icon={CheckCircle2}
              tone={result.is_valid ? "success" : "danger"}
            />
            <KpiCard
              label="Simulated Energy Charges"
              value={`INR ${result.optimized_cost_inr.toLocaleString()}`}
              subtext={`Saved INR ${result.cost_savings_inr.toFixed(2)} (${result.cost_savings_pct.toFixed(2)}%) vs INR ${result.original_cost_inr.toLocaleString()}`}
              icon={IndianRupee}
              tone={result.cost_savings_inr >= 0 ? "success" : "default"}
            />
            <KpiCard
              label="Flat Participation & Status"
              value={`${result.rescheduled_devices} Devices Shifted`}
              subtext={`${result.participating_flats} opted-in flats · ${result.constraint_violations.length} violations · ${result.status.toUpperCase()}`}
              icon={Sliders}
              tone={result.is_valid ? "success" : "danger"}
            />
          </div>

          {/* Animated Flat-Level Load-Shifting Simulation */}
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SectionHeader
                title="Watch How Flat-Level Optimization Works"
                subtitle="Play back actual MILP appliance shifts across GreenView Residency flats and observe society peak & cost drop."
              />
              <select
                value={animFilterBld}
                onChange={(e) => {
                  setAnimFilterBld(e.target.value);
                  setAnimStep(0);
                  setIsPlaying(false);
                }}
                className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[12px]"
              >
                <option value="ALL">All Buildings</option>
                {ALL_BUILDINGS.map((b) => (
                  <option key={b} value={b}>
                    {b.replace("BLD_", "Building ")}
                  </option>
                ))}
              </select>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setIsPlaying((p) => !p)}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#1D4ED8] px-3 py-1.5 text-[12px] font-semibold text-white hover:bg-[#1E40AF]"
              >
                {isPlaying ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                {isPlaying ? "Pause" : animStep > 0 && animStep < maxStep ? "Resume" : "Play Optimization"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setIsPlaying(false);
                  setAnimStep(0);
                }}
                className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[12px] font-medium hover:bg-[#F8FAFC]"
              >
                <RotateCcw className="h-3.5 w-3.5" /> Restart
              </button>
              <button
                type="button"
                onClick={() => setAnimStep((s) => Math.max(0, s - 1))}
                className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[12px] hover:bg-[#F8FAFC]"
              >
                <SkipBack className="h-3.5 w-3.5" /> Step Back
              </button>
              <button
                type="button"
                onClick={() => setAnimStep((s) => Math.min(maxStep, s + 1))}
                className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[12px] hover:bg-[#F8FAFC]"
              >
                Step Forward <SkipForward className="h-3.5 w-3.5" />
              </button>

              <div className="ml-auto flex items-center gap-1.5 text-[12px]">
                <span className="text-[#64748B]">Speed:</span>
                {([0.5, 1, 2] as const).map((sp) => (
                  <button
                    key={sp}
                    type="button"
                    onClick={() => setSpeed(sp)}
                    className={`rounded border px-2 py-0.5 ${
                      speed === sp
                        ? "border-[#1D4ED8] bg-[#EFF6FF] font-semibold text-[#1D4ED8]"
                        : "border-[#E2E8F0]"
                    }`}
                  >
                    {sp}x
                  </button>
                ))}
              </div>
            </div>

            {/* Live Animation KPIs */}
            <div className="mt-4 grid grid-cols-2 gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-[12px] sm:grid-cols-4">
              <div>
                <span className="text-[#64748B]">Transition Peak (Illustrative):</span>
                <div className="font-mono text-[15px] font-semibold text-[#0F172A]">
                  {animState.curPeak.toFixed(1)} kW{" "}
                  <span className="text-[11px] font-normal text-[#64748B]">
                    (Final: {result.optimized_peak_kw.toFixed(1)} kW)
                  </span>
                </div>
              </div>
              <div>
                <span className="text-[#64748B]">Transition Energy Cost:</span>
                <div className="font-mono text-[15px] font-semibold text-[#0F172A]">
                  INR {animState.curCost.toLocaleString()}
                </div>
              </div>
              <div>
                <span className="text-[#64748B]">Devices Shifted So Far:</span>
                <div className="font-mono text-[15px] font-semibold text-[#1D4ED8]">
                  {animState.processedDevices} / {result.rescheduled_devices}
                </div>
              </div>
              <div>
                <span className="text-[#64748B]">Animation Progress:</span>
                <input
                  type="range"
                  min={0}
                  max={maxStep}
                  value={animStep}
                  onChange={(e) => {
                    setIsPlaying(false);
                    setAnimStep(Number(e.target.value));
                  }}
                  className="mt-1 w-full"
                />
              </div>
            </div>

            {animState.latestBatch.length > 0 && (
              <div className="mt-3 rounded-md border border-[#BBF7D0] bg-[#ECFDF5] px-3 py-2 text-[12px] text-[#065F46]">
                <strong>Active Shift Step {animStep}:</strong>{" "}
                {animState.latestBatch
                  .slice(0, 3)
                  .map(
                    (d) =>
                      `Flat ${d.flat_number} — ${d.device_name} moved from ${d.original_intervals} to ${d.recommended_intervals}`
                  )
                  .join(" · ")}
                {animState.latestBatch.length > 3
                  ? ` (+${animState.latestBatch.length - 3} more)`
                  : ""}
              </div>
            )}

            <div className="mt-4 h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={animState.chartRows}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="hour" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                  <Tooltip />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="original_kw"
                    name="Original Demand (kW)"
                    stroke="#DC2626"
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="animated_kw"
                    name="Current Simulated Demand (kW)"
                    stroke="#1D4ED8"
                    strokeWidth={2.5}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="optimized_kw"
                    name="Final MILP Optimized (kW)"
                    stroke="#059669"
                    strokeWidth={2}
                    strokeDasharray="4 4"
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>

          {/* Flat-Specific Appliance Recommendations */}
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SectionHeader
                title="Flat-Specific Appliance Recommendations"
                subtitle="Exact original vs MILP-recommended operating windows, delivered energy, and ToU tariff cost savings."
              />
              <select
                value={recFilter}
                onChange={(e) => setRecFilter(e.target.value)}
                className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[12px]"
              >
                <option value="shifted">Shifted Appliances Only ({result.rescheduled_devices})</option>
                <option value="all">All Eligible Requests ({result.total_eligible_devices})</option>
              </select>
            </div>

            <div className="mt-4 max-h-96 overflow-auto rounded-lg border border-[#E2E8F0]">
              <table className="w-full text-left text-[12px]">
                <thead className="sticky top-0 border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                  <tr>
                    <th className="px-3 py-2">Flat</th>
                    <th className="px-3 py-2">Resident</th>
                    <th className="px-3 py-2">Device</th>
                    <th className="px-3 py-2">Original Time</th>
                    <th className="px-3 py-2">Recommended Time</th>
                    <th className="px-3 py-2">Energy</th>
                    <th className="px-3 py-2">Savings (INR)</th>
                    <th className="px-3 py-2">Constraints</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0] bg-white">
                  {displayedRecs.map((r) => (
                    <tr key={r.request_id}>
                      <td className="px-3 py-2 font-mono font-semibold">{r.flat_number}</td>
                      <td className="px-3 py-2">{r.resident_name}</td>
                      <td className="px-3 py-2">{r.device_name}</td>
                      <td className="px-3 py-2 font-mono text-[#64748B]">{r.original_intervals}</td>
                      <td className="px-3 py-2 font-mono font-semibold text-[#059669]">
                        {r.recommended_intervals}
                      </td>
                      <td className="px-3 py-2 font-mono">{r.delivered_energy_kwh} kWh</td>
                      <td className="px-3 py-2 font-mono font-semibold text-[#059669]">
                        {r.estimated_cost_savings_inr >= 0 ? "+" : ""}
                        {r.estimated_cost_savings_inr.toFixed(2)}
                      </td>
                      <td className="px-3 py-2">
                        <span className="rounded bg-[#ECFDF5] px-2 py-0.5 text-[11px] font-medium text-[#059669]">
                          {r.constraint_satisfied ? "Satisfied" : "Violation"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {/* Simulated Resident Notifications */}
          <Card>
            <div className="flex items-center justify-between">
              <SectionHeader
                title={`Simulated Resident Notifications (${result.notifications.length} Previews)`}
                subtitle="Demonstration preview only — external SMS, email, and WhatsApp dispatch is strictly disabled."
              />
              <Bell className="h-5 w-5 text-[#1D4ED8]" />
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
              {result.notifications.slice(0, 6).map((n) => (
                <div
                  key={n.notification_id}
                  className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-[12px]"
                >
                  <div className="flex items-center justify-between font-semibold text-[#0F172A]">
                    <span>
                      Flat {n.flat_number} · {n.device_name}
                    </span>
                    <span className="rounded bg-[#EFF6FF] px-2 py-0.5 text-[10px] text-[#1D4ED8]">
                      Simulated Preview (Not Sent)
                    </span>
                  </div>
                  <p className="mt-1.5 text-[#334155]">{n.message}</p>
                </div>
              ))}
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
