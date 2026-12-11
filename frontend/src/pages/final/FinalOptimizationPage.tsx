import { useEffect, useMemo, useRef, useState } from "react";
import {
  Download,
  Mail,
  Pause,
  Play,
  RotateCcw,
  Send,
  SkipBack,
  SkipForward,
  Sliders,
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
  finalApi,
  type FinalOptimizationResponse,
  type PreviewAllEmailResponse,
  type SendAllEmailResponse,
} from "../../api/finalClient";
import { ApplianceIcon } from "../../components/final/ApplianceIcon";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import {
  Card,
  INPUT_CLS,
  MetricStrip,
  PageHeader,
  PrimaryButton,
  SecondaryButton,
  SecondaryLink,
  SectionHeader,
} from "../../components/ui/DesignSystem";
import { useGlobalDate } from "../../context/GlobalDateContext";

const CATEGORIES = ["Washing Machine", "Water Heater", "Dishwasher", "EV Charger"];
const HOURS_24 = Array.from({ length: 24 }, (_, h) => h);

export function FinalOptimizationPage() {
  const { selectedDate: forecastDate, setSelectedDate: setForecastDate } = useGlobalDate();
  const [flexLevel, setFlexLevel] = useState<"default" | "low" | "medium" | "high" | "custom">("default");
  const [customFlexPct, setCustomFlexPct] = useState("12");
  const [selectedCats, setSelectedCats] = useState<string[]>(CATEGORIES);
  const [result, setResult] = useState<FinalOptimizationResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Animation & synchronized 24h simulation state
  const [animStep, setAnimStep] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [speed, setSpeed] = useState<0.5 | 1 | 2 | 4>(1);
  const [animFilterFlat, setAnimFilterFlat] = useState("");
  const [simHour, setSimHour] = useState(19);
  const [simFlat, setSimFlat] = useState("305");
  const [recFilter, setRecFilter] = useState("shifted");

  // Real SMTP email state (Send Notification to All -> per-flat HTML email + admin success message)
  const [emailPreview, setEmailPreview] = useState<PreviewAllEmailResponse | null>(null);
  const [flatAssignments, setFlatAssignments] = useState<Record<string, string>>({});
  const [confirmSendOpen, setConfirmSendOpen] = useState(false);
  const [emailSending, setEmailSending] = useState(false);
  const [emailResult, setEmailResult] = useState<SendAllEmailResponse | null>(null);
  const optSeqRef = useRef(0);
  const optAbortRef = useRef<AbortController | null>(null);

  const runOpt = async () => {
    const seq = ++optSeqRef.current;
    optAbortRef.current?.abort();
    const controller = new AbortController();
    optAbortRef.current = controller;

    setLoading(true);
    setError(null);
    setResult(null);
    setIsPlaying(false);
    setEmailResult(null);
    try {
      const res = await finalApi.optimize(
        {
          forecast_date: forecastDate,
          allowed_categories: selectedCats,
          flexibility_level: flexLevel,
          custom_flexibility_pct: flexLevel === "custom" ? Number(customFlexPct) || 10 : null,
        },
        controller.signal
      );
      if (seq !== optSeqRef.current) return;
      setResult(res);
      setAnimStep(0);
      const firstShifted = res.device_recommendations.find((r) => r.was_shifted) ?? res.device_recommendations[0];
      if (firstShifted) {
        setSimFlat(firstShifted.flat_number);
      }
      const prev = await finalApi.previewAllEmails();
      if (seq !== optSeqRef.current) return;
      setEmailPreview(prev);
      setFlatAssignments(prev.flat_assignments || {});
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (seq !== optSeqRef.current) return;
      setError(err instanceof Error ? err.message : "MILP peak optimization failed.");
    } finally {
      if (seq === optSeqRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void runOpt();
  }, [forecastDate]);

  const shiftedBatches = useMemo(() => {
    if (!result) return [];
    const q = animFilterFlat.trim();
    const shifted = result.device_recommendations.filter(
      (r) => r.was_shifted && (!q || r.flat_number.includes(q))
    );
    const batchSize = Math.max(1, Math.ceil(shifted.length / 18));
    const out: Array<typeof shifted> = [];
    for (let i = 0; i < shifted.length; i += batchSize) {
      out.push(shifted.slice(i, i + batchSize));
    }
    return out;
  }, [result, animFilterFlat]);

  const maxStep = shiftedBatches.length;

  useEffect(() => {
    if (!isPlaying || maxStep === 0) return;
    const ms = speed === 4 ? 220 : speed === 2 ? 450 : speed === 0.5 ? 1400 : 800;
    const id = window.setInterval(() => {
      setAnimStep((p) => {
        if (p >= maxStep) {
          setIsPlaying(false);
          return p;
        }
        return p + 1;
      });
    }, ms);
    return () => window.clearInterval(id);
  }, [isPlaying, speed, maxStep]);

  const animState = useMemo(() => {
    if (!result) return null;
    const cur = [...result.original_total_kw];
    let movedCount = 0;
    const activeFlats = new Set<string>();
    let lastBatch: (typeof result.device_recommendations) = [];

    for (let b = 0; b < Math.min(animStep, shiftedBatches.length); b++) {
      const batch = shiftedBatches[b] ?? [];
      lastBatch = batch;
      for (const dev of batch) {
        movedCount += 1;
        for (const s of dev.original_slots) {
          if (s >= 0 && s < 24) cur[s] = Math.max(0, (cur[s] ?? 0) - dev.power_kw);
        }
        for (const s of dev.recommended_slots) {
          if (s >= 0 && s < 24) cur[s] = (cur[s] ?? 0) + dev.power_kw;
        }
      }
    }
    for (const dev of lastBatch) activeFlats.add(dev.flat_number);

    const isFinalUnfiltered = !animFilterFlat.trim() && animStep >= maxStep;
    const finalLine = isFinalUnfiltered ? result.optimized_total_kw : cur.map((v) => Number(v.toFixed(2)));
    const curPeak = Math.max(...finalLine);

    return {
      chartRows: result.hourly_timestamps.map((ts, h) => ({
        hour: ts.slice(11, 16),
        original_kw: result.original_total_kw[h],
        current_kw: finalLine[h],
        optimized_kw: result.optimized_total_kw[h],
      })),
      curPeak: Number(curPeak.toFixed(2)),
      movedCount,
      lastBatch,
      highlightedFlats: activeFlats,
    };
  }, [result, animStep, shiftedBatches, animFilterFlat, maxStep]);

  const timelineRows = useMemo(() => {
    if (!result) return [];
    const q = animFilterFlat.trim();
    const shifted = result.device_recommendations.filter(
      (r) => r.was_shifted && (!q || r.flat_number.includes(q))
    );
    return shifted.slice(0, 18);
  }, [result, animFilterFlat]);

  const handleSendAllEmails = async () => {
    setEmailSending(true);
    setEmailResult(null);
    try {
      const res = await finalApi.sendAllEmails(flatAssignments, false);
      setEmailResult(res);
    } catch (err) {
      setEmailResult({
        status: "failed_client_error",
        recipients_targeted: 0,
        sent_count: 0,
        duplicate_count: 0,
        failed_count: 1,
        flat_assignments: flatAssignments,
        subject: "",
        body_preview: err instanceof Error ? err.message : "Failed to send notifications.",
        html_preview: "",
        results: [],
      });
    } finally {
      setEmailSending(false);
    }
  };

  const toggleCat = (cat: string) => {
    if (selectedCats.includes(cat)) {
      if (selectedCats.length > 1) setSelectedCats(selectedCats.filter((c) => c !== cat));
    } else {
      setSelectedCats([...selectedCats, cat]);
    }
  };

  // Synchronized 24h simulator data for selected hour & flat
  const simHourRecs = useMemo(() => {
    if (!result) return { beforeActiveSoc: 0, afterActiveSoc: 0, flatBefore: [] as string[], flatAfter: [] as string[] };
    let bCnt = 0;
    let aCnt = 0;
    const fBefore: string[] = [];
    const fAfter: string[] = [];
    for (const r of result.device_recommendations) {
      const inOrig = r.original_slots.includes(simHour);
      const inOpt = r.recommended_slots.includes(simHour);
      if (inOrig) bCnt += 1;
      if (inOpt) aCnt += 1;
      if (r.flat_number === simFlat) {
        if (inOrig) fBefore.push(`${r.appliance_name} (${r.power_kw} kW)`);
        if (inOpt) fAfter.push(`${r.appliance_name} (${r.power_kw} kW)`);
      }
    }
    return { beforeActiveSoc: bCnt, afterActiveSoc: aCnt, flatBefore: fBefore, flatAfter: fAfter };
  }, [result, simHour, simFlat]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Peak Demand Optimization — Coordinated 200-Flat MILP (Minimize P_max)"
        subtitle="Schedule flexible appliances across GreenView Residency to shave building-wide peak electricity demand while preserving required appliance energy."
      />

      {/* Optimization Controls (Pure Peak Minimization, Zero Cost/Tariff Settings) */}
      <Card>
        <SectionHeader
          title="1. Optimization Controls (Objective: Minimize Peak Demand P_max)"
          subtitle="Considers all eligible flexible appliances across all 200 flats while protecting essential appliances."
        />
        <div className="mt-4 flex flex-wrap items-end gap-4">
          <div className="w-full sm:w-44">
            <label className="block text-[12px] font-medium text-[#64748B]">Forecast Date</label>
            <input
              type="date"
              value={forecastDate}
              min="2024-01-08"
              max="2028-12-31"
              onChange={(e) => setForecastDate(e.target.value)}
              className={`mt-1.5 ${INPUT_CLS}`}
            />
          </div>

          <div className="min-w-0 flex-1">
            <label className="block text-[12px] font-medium text-[#64748B]">
              Flexible Electricity Usage Share
            </label>
            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              {(
                [
                  { id: "default", label: "Default (All Eligible)" },
                  { id: "low", label: "Low (5%)" },
                  { id: "medium", label: "Medium (10%)" },
                  { id: "high", label: "High (18%)" },
                  { id: "custom", label: "Custom (%)" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setFlexLevel(opt.id)}
                  className={`h-[40px] rounded-lg border px-3.5 text-[13px] font-medium transition-colors duration-150 ${
                    flexLevel === opt.id
                      ? "border-[#0A3D6B] bg-[#0A3D6B] text-white"
                      : "border-[#E2E8F0] bg-white text-[#334155] hover:bg-[#F8FAFC]"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
              {flexLevel === "custom" && (
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={customFlexPct}
                    onChange={(e) => setCustomFlexPct(e.target.value)}
                    className={`${INPUT_CLS} !w-24 tabular-nums`}
                  />
                  <span className="text-[12px] text-[#64748B]">%</span>
                </div>
              )}
            </div>
          </div>

          <div className="shrink-0">
            <PrimaryButton onClick={() => void runOpt()} disabled={loading}>
              <Sliders className="h-[18px] w-[18px]" />
              Optimize Peak Demand
            </PrimaryButton>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#E2E8F0] pt-4 text-[13px]">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-[#64748B]">Flexible Appliance Categories:</span>
            {CATEGORIES.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => toggleCat(c)}
                className={`h-[40px] rounded-lg border px-3.5 font-medium transition-colors duration-150 ${
                  selectedCats.includes(c)
                    ? "border-[#0A3D6B] bg-[#EFF6FF] text-[#0A3D6B]"
                    : "border-[#E2E8F0] bg-white text-[#64748B] hover:bg-[#F8FAFC]"
                }`}
              >
                {c}
              </button>
            ))}
          </div>
          <p className="text-[12px] text-[#64748B]">
            Share percentage indicates eligible flexible energy of daily demand, not a guaranteed peak reduction.
          </p>
        </div>
      </Card>

      {error && <ErrorBanner title="Optimization error" message={error} />}
      {loading && (
        <LoadingState
          label={`Solving 200-flat MILP peak minimization for ${forecastDate} with HiGHS...`}
        />
      )}

      {!loading && result && result.forecast_date !== forecastDate && (
        <div className="rounded-[8px] border border-[#FDE68A] bg-[#FFFBEB] px-4 py-3 text-[13px] text-[#92400E]">
          Optimization results for <strong>{forecastDate}</strong> are not yet loaded. Click{" "}
          <strong>Optimize Peak Demand</strong> to run MILP optimization for this date.
        </div>
      )}

      {result && result.forecast_date === forecastDate && animState && (
        <>
          {result.uses_simulated_future_schedules && (
            <div className="rounded-[8px] border border-[#BAE6FD] bg-[#F0F9FF] px-4 py-2.5 text-[13px] text-[#075985]">
              <strong>Future Forecast Optimization ({result.forecast_date}):</strong> Using recursive ML demand predictions (+{result.forecast_days_beyond_dataset ?? 1} day(s) beyond 2026-05-31) with simulated flexible appliance schedules. No actual future meter readings required.
            </div>
          )}
          {/* Pure Peak & Energy KPIs (Stitch Hairline Metric Strip) */}
          <MetricStrip
            items={[
              {
                label: "Original Building Peak",
                value: `${result.original_peak_kw.toFixed(2)} kW`,
                rightNote: `${result.total_energy_before_kwh.toLocaleString()} kWh`,
                tone: "primary",
              },
              {
                label: "Optimized Building Peak",
                value: `${result.optimized_peak_kw.toFixed(2)} kW`,
                rightNote: result.energy_conserved ? "100% Conserved" : "Check",
                tone: result.is_valid ? "neutral" : "critical",
              },
              {
                label: "Peak Demand Reduction",
                value: `${result.peak_reduction_pct.toFixed(2)}%`,
                rightNote: `-${result.peak_reduction_kw.toFixed(2)} kW`,
                tone: result.is_valid ? "success" : "critical",
              },
              {
                label: "Rescheduled Appliances",
                value: `${result.appliances_rescheduled} Shifted`,
                rightNote: `${result.flats_with_schedule_changes} flats`,
                tone: "neutral",
              },
            ]}
          />

          {/* Animated Flat-Level Load-Shifting Simulation + Mini 20x10 Grid */}
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SectionHeader
                title="Watch How Flat-Level Optimization Works"
                subtitle="Play back actual MILP appliance shifts across flats while highlighting active flats on the 20×10 building grid."
              />
              <input
                type="text"
                value={animFilterFlat}
                onChange={(e) => {
                  setAnimFilterFlat(e.target.value);
                  setAnimStep(0);
                  setIsPlaying(false);
                }}
                placeholder="Filter flat (e.g. 305)"
                className={`${INPUT_CLS} !w-44`}
              />
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-2">
              <PrimaryButton onClick={() => setIsPlaying((p) => !p)}>
                {isPlaying ? <Pause className="h-[18px] w-[18px]" /> : <Play className="h-[18px] w-[18px]" />}
                {isPlaying ? "Pause" : animStep > 0 && animStep < maxStep ? "Resume" : "Play Optimization"}
              </PrimaryButton>
              <SecondaryButton onClick={() => { setIsPlaying(false); setAnimStep(0); }}>
                <RotateCcw className="h-[18px] w-[18px]" /> Restart
              </SecondaryButton>
              <SecondaryButton onClick={() => setAnimStep((s) => Math.max(0, s - 1))}>
                <SkipBack className="h-[18px] w-[18px]" /> Step Back
              </SecondaryButton>
              <SecondaryButton onClick={() => setAnimStep((s) => Math.min(maxStep, s + 1))}>
                Step Forward <SkipForward className="h-[18px] w-[18px]" />
              </SecondaryButton>
              <div className="ml-auto flex items-center gap-1.5 text-[13px]">
                <span className="text-[#64748B]">Speed:</span>
                {([0.5, 1, 2, 4] as const).map((sp) => (
                  <button
                    key={sp}
                    type="button"
                    onClick={() => setSpeed(sp)}
                    className={`h-[42px] rounded-[8px] border px-3 font-semibold transition-colors duration-150 ${
                      speed === sp
                        ? "border-[#0369A1] bg-[#E0F2FE] text-[#075985]"
                        : "border-[#E2E8F0] bg-white text-[#334155] hover:bg-[#F4F7FB]"
                    }`}
                  >
                    {sp}x
                  </button>
                ))}
              </div>
            </div>

            <div className="mt-3 grid grid-cols-2 gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-[12px] sm:grid-cols-4">
              <div>
                <span className="text-[#64748B]">Explanatory Transition Peak:</span>
                <div className="font-mono text-[15px] font-semibold text-[#0F172A]">
                  {animState.curPeak.toFixed(2)} kW{" "}
                  <span className="text-[11px] font-normal text-[#64748B]">(Final: {result.optimized_peak_kw.toFixed(2)} kW)</span>
                </div>
              </div>
              <div>
                <span className="text-[#64748B]">Total Energy Preserved:</span>
                <div className="font-mono text-[15px] font-semibold text-[#059669]">
                  {result.total_energy_after_kwh.toLocaleString()} kWh
                </div>
              </div>
              <div>
                <span className="text-[#64748B]">Devices Shifted So Far:</span>
                <div className="font-mono text-[15px] font-semibold text-[#1D4ED8]">
                  {animState.movedCount} / {result.appliances_rescheduled}
                </div>
              </div>
              <div>
                <span className="text-[#64748B]">Progress Slider:</span>
                <input type="range" min={0} max={maxStep} value={animStep} onChange={(e) => { setIsPlaying(false); setAnimStep(Number(e.target.value)); }} className="mt-1 w-full" />
              </div>
            </div>

            {animState.lastBatch.length > 0 && (
              <div className="mt-3 rounded-md border border-[#A7F3D0] bg-[#ECFDF5] px-3 py-2 text-[12px] text-[#065F46]">
                <strong>Transition Step {animStep} (Explanatory View):</strong>{" "}
                {animState.lastBatch
                  .slice(0, 3)
                  .map((d) => `Flat ${d.flat_number} — ${d.appliance_name} moving ${d.original_time} → ${d.recommended_time}`)
                  .join(" · ")}
                {animState.lastBatch.length > 3 ? ` (+${animState.lastBatch.length - 3} more)` : ""}
              </div>
            )}

            <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
              <div className="h-72 lg:col-span-2">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={animState.chartRows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="hour" tick={{ fontSize: 11, fill: "#64748B" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="original_kw" name="Original Demand (kW)" stroke="#D97706" strokeWidth={2.2} dot={false} />
                    <Line type="monotone" dataKey="current_kw" name="Current Transition (kW)" stroke="#075985" strokeWidth={2} strokeDasharray="4 4" dot={false} />
                    <Line type="monotone" dataKey="optimized_kw" name="Optimized Demand (kW)" stroke="#059669" strokeWidth={2.5} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>

              {/* Mini 20x10 Flat Grid Highlighting Shifting Flats */}
              <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <div className="mb-2 text-[12px] font-semibold text-[#0F172A]">
                  Active Shifting Flats on Building Grid
                </div>
                <div className="grid grid-cols-10 gap-0.5">
                  {Array.from({ length: 20 }, (_, i) => 20 - i).flatMap((fl) =>
                    Array.from({ length: 10 }, (_, u) => {
                      const fn = `${fl}${String(u + 1).padStart(2, "0")}`;
                      const isActive = animState.highlightedFlats.has(fn);
                      return (
                        <div
                          key={fn}
                          title={`Flat ${fn}`}
                          className={`rounded-sm border py-0.5 text-center font-mono text-[8px] ${
                            isActive
                              ? "border-[#059669] bg-[#059669] font-bold text-white"
                              : "border-[#E2E8F0] bg-white text-[#94A3B8]"
                          }`}
                        >
                          {fn}
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            </div>

            {/* 24-Hour Animated Device Shifting Timeline */}
            <div className="mt-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-[#334155]">
                <span className="font-semibold text-[#0F172A]">
                  24-Hour Animated Device Shifting Timeline
                </span>
                <div className="flex flex-wrap items-center gap-4">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-3 w-3 rounded-sm bg-orange-400" aria-hidden="true" />
                    Original Hours
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-3 w-3 rounded-sm bg-emerald-600" aria-hidden="true" />
                    Optimized Hours
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-3 w-3 rounded-sm bg-sky-600" aria-hidden="true" />
                    Overlapping / Unchanged
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-3 w-3 rounded-sm bg-slate-200" aria-hidden="true" />
                    Inactive
                  </span>
                </div>
              </div>

              <div className="overflow-x-auto rounded-xl border border-[#E2E8F0] bg-white p-3">
                <div className="min-w-[800px] space-y-1.5">
                  <div className="flex items-center gap-3 border-b border-[#E2E8F0] pb-1.5 text-[10px] font-semibold text-[#64748B]">
                    <div className="w-60 shrink-0">Flat &amp; Appliance</div>
                    <div className="grid flex-1 grid-cols-24 gap-0.5 text-center">
                      {HOURS_24.map((h) => (
                        <div key={h}>{String(h).padStart(2, "0")}</div>
                      ))}
                    </div>
                  </div>
                  {timelineRows.map((rec) => {
                    const isMoved =
                      animStep >= maxStep ||
                      shiftedBatches
                        .slice(0, animStep)
                        .some((b) => b.some((x) => x.request_id === rec.request_id));
                    const isCurrentFlat = animState.highlightedFlats.has(rec.flat_number);
                    return (
                      <div
                        key={rec.request_id}
                        className={`flex items-center gap-3 rounded-lg px-2 py-1 transition-colors ${
                          isCurrentFlat ? "bg-sky-50 ring-1 ring-sky-300" : ""
                        }`}
                      >
                        <div className="flex w-60 shrink-0 items-center gap-2">
                          <ApplianceIcon
                            name={rec.appliance_name}
                            category={rec.category}
                            active={isCurrentFlat}
                            size="sm"
                          />
                          <div className="min-w-0">
                            <p className="truncate text-[12px] font-semibold text-[#0F172A]">
                              Flat {rec.flat_number} · {rec.appliance_name}
                            </p>
                            <p className="truncate text-[10px] text-[#64748B]">
                              {isMoved
                                ? `Moved -> ${rec.recommended_time}`
                                : `Original: ${rec.original_time}`}
                            </p>
                          </div>
                        </div>
                        <div className="grid flex-1 grid-cols-24 gap-0.5">
                          {HOURS_24.map((h) => {
                            const origOn = rec.original_slots.includes(h);
                            const optOn = rec.recommended_slots.includes(h);
                            let cls = "bg-slate-200";
                            let label = "Inactive";
                            if (!isMoved) {
                              if (origOn) {
                                cls = "bg-orange-400";
                                label = "Original Schedule";
                              }
                            } else if (origOn && optOn) {
                              cls = "bg-sky-600";
                              label = "Overlapping / Unchanged";
                            } else if (!origOn && optOn) {
                              cls = "bg-emerald-600";
                              label = "Optimized Operating Hour";
                            } else if (origOn && !optOn) {
                              cls = "bg-orange-200 border border-orange-400";
                              label = "Vacated Original Hour";
                            }
                            return (
                              <div
                                key={h}
                                title={`Flat ${rec.flat_number} ${rec.appliance_name} · ${String(h).padStart(2, "0")}:00 — ${label}`}
                                className={`h-5 rounded-[3px] transition-all duration-300 ${cls}`}
                              />
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </Card>

          {/* Complete 24-Hour Synchronized Operation Simulator */}
          <Card>
            <SectionHeader
              title="Complete 24-Hour Synchronized Operation Simulator"
              subtitle="Inspect building demand, active flexible appliances, and an individual flat's running appliances at any hour."
            />
            <div className="mt-3 grid grid-cols-1 gap-4 md:grid-cols-3">
              <div>
                <label className="block text-[12px] font-medium text-[#64748B]">
                  Simulated Hour ({String(simHour).padStart(2, "0")}:00)
                </label>
                <input type="range" min={0} max={23} value={simHour} onChange={(e) => setSimHour(Number(e.target.value))} className="mt-2 w-full" />
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#64748B]">Inspect Flat Number</label>
                <input type="text" value={simFlat} onChange={(e) => setSimFlat(e.target.value.trim())} className="mt-1 w-28 rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]" />
              </div>
              <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-[12px]">
                <div>Building Demand @ {String(simHour).padStart(2, "0")}:00: <strong>{result.original_total_kw[simHour]} kW</strong> → <strong className="text-[#059669]">{result.optimized_total_kw[simHour]} kW</strong></div>
                <div>Active Flexible Appliances: <strong>{simHourRecs.beforeActiveSoc}</strong> before → <strong className="text-[#059669]">{simHourRecs.afterActiveSoc}</strong> after</div>
              </div>
            </div>
            <div className="mt-3 grid grid-cols-1 gap-3 text-[12px] md:grid-cols-2">
              <div className="rounded border border-[#E2E8F0] p-3">
                <strong className="text-[#0F172A]">Flat {simFlat} Before Optimization @ {String(simHour).padStart(2, "0")}:00:</strong>{" "}
                {simHourRecs.flatBefore.length > 0 ? simHourRecs.flatBefore.join(", ") : "No flexible appliances running"}
              </div>
              <div className="rounded border border-[#A7F3D0] bg-[#ECFDF5] p-3">
                <strong className="text-[#065F46]">Flat {simFlat} After Optimization @ {String(simHour).padStart(2, "0")}:00:</strong>{" "}
                {simHourRecs.flatAfter.length > 0 ? simHourRecs.flatAfter.join(", ") : "No flexible appliances running"}
              </div>
            </div>
          </Card>

          {/* Real Backend SMTP Email Notification Workflow (Send Notification to All -> Per-Flat HTML) */}
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <SectionHeader
                title="Send Notification to All"
                subtitle="Sends each flat owner ONLY their own flat's schedule update with Red (Avoid Peak) and Blue (Recommended Date & Time) highlights."
              />
              <Mail className="h-5 w-5 text-[#1D4ED8]" />
            </div>

            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-[8px] border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-[13px]">
              <div className="text-[#334155]">
                Each flat owner will receive an individual email containing only their flat&apos;s updated appliance schedule.
              </div>
              {!confirmSendOpen ? (
                <PrimaryButton onClick={() => setConfirmSendOpen(true)} disabled={emailSending}>
                  <Send className="h-[18px] w-[18px]" />
                  {emailSending ? "Sending..." : "Send Notification to All"}
                </PrimaryButton>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[13px] font-medium text-[#0F172A]">
                    Confirm sending notifications?
                  </span>
                  <PrimaryButton
                    onClick={() => {
                      setConfirmSendOpen(false);
                      void handleSendAllEmails();
                    }}
                    disabled={emailSending}
                  >
                    Confirm Send
                  </PrimaryButton>
                  <SecondaryButton onClick={() => setConfirmSendOpen(false)}>
                    Cancel
                  </SecondaryButton>
                </div>
              )}
            </div>

            {emailPreview && (
              <div className="mt-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <div className="mb-2 text-[12px] font-semibold text-[#0F172A]">
                  Sample Flat-Owner Email Preview (Flat {emailPreview.preview_flat_number}) — Subject:{" "}
                  <span className="font-normal">{emailPreview.subject}</span>
                </div>
                <iframe
                  title="Flat Owner Email Preview"
                  srcDoc={emailPreview.html_body}
                  className="h-72 w-full rounded border border-[#E2E8F0] bg-white"
                />
              </div>
            )}

            {emailResult && (
              <div
                className={`mt-3 rounded-lg border px-3 py-2.5 text-[13px] font-medium ${
                  emailResult.sent_count > 0 && emailResult.failed_count === 0
                    ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#065F46]"
                    : "border-[#FCD34D] bg-[#FFFBEB] text-[#92400E]"
                }`}
              >
                {emailResult.sent_count > 0 && emailResult.failed_count === 0
                  ? "Message sent successfully."
                  : emailResult.duplicate_count === emailResult.recipients_targeted &&
                    emailResult.recipients_targeted > 0
                  ? "Messages already sent for this optimization run."
                  : "Unable to send messages. Check SMTP configuration."}
              </div>
            )}
          </Card>

          {/* Flat-Specific Appliance Recommendations Table + Downloads */}
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SectionHeader
                title="Flat-Specific Appliance Recommendations"
                subtitle="Exact MILP schedules preserving required duration & energy for all eligible flexible appliances."
              />
              <div className="flex flex-wrap items-center gap-3">
                <select value={recFilter} onChange={(e) => setRecFilter(e.target.value)} className="h-[42px] rounded-[8px] border border-[#E2E8F0] bg-white px-3 text-[14px] text-[#0F172A]">
                  <option value="shifted">Shifted Only ({result.appliances_rescheduled})</option>
                  <option value="all">All Requests ({result.appliances_considered})</option>
                </select>
                <SecondaryLink href={finalApi.flexibleDevicesPdfUrl(forecastDate)} download>
                  <Download className="h-[18px] w-[18px] text-[#075985]" /> Download Flexible Device Report (PDF)
                </SecondaryLink>
                <SecondaryLink href={finalApi.downloadUrl("optimization_recommendations", "csv")} download>
                  <Download className="h-[18px] w-[18px]" /> CSV
                </SecondaryLink>
                <SecondaryLink
                  href={finalApi.downloadUrl("optimization_recommendations", "xlsx")}
                  download
                  className="!border-[#0369A1] !bg-[#0369A1] !text-white hover:!bg-[#075985]"
                >
                  <Download className="h-[18px] w-[18px]" /> Excel
                </SecondaryLink>
              </div>
            </div>

            <div className="mt-4 max-h-96 overflow-auto rounded-lg border border-[#E2E8F0]">
              <table className="w-full text-left text-[13px]">
                <thead className="sticky top-0 z-10 border-b border-[#E2E8F0] bg-[#F4F7FB] text-[12px] font-semibold text-[#64748B]">
                  <tr>
                    <th className="px-3 py-2">Flat</th>
                    <th className="px-3 py-2">Floor</th>
                    <th className="px-3 py-2">Resident</th>
                    <th className="px-3 py-2">Appliance</th>
                    <th className="px-3 py-2">Power</th>
                    <th className="px-3 py-2">Original Time</th>
                    <th className="px-3 py-2">Recommended Time</th>
                    <th className="px-3 py-2">Required / Delivered</th>
                    <th className="px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0] bg-white">
                  {result.device_recommendations
                    .filter((r) => (recFilter === "shifted" ? r.was_shifted : true))
                    .slice(0, 100)
                    .map((r) => (
                      <tr key={r.request_id}>
                        <td className="px-3 py-2 font-mono font-semibold">{r.flat_number}</td>
                        <td className="px-3 py-2">{r.floor_number}</td>
                        <td className="px-3 py-2">{r.resident_name}</td>
                        <td className="px-3 py-2">
                          <span className="inline-flex items-center gap-2">
                            <ApplianceIcon name={r.appliance_name} category={r.category} active={r.was_shifted} size="sm" />
                            <span>{r.appliance_name}</span>
                          </span>
                        </td>
                        <td className="px-3 py-2 font-mono">{r.power_kw.toFixed(2)} kW</td>
                        <td className="px-3 py-2 font-mono text-[#64748B]">{r.original_time}</td>
                        <td className="px-3 py-2 font-mono font-semibold text-[#059669]">{r.recommended_time}</td>
                        <td className="px-3 py-2 font-mono">{r.required_energy_kwh} / {r.delivered_energy_kwh} kWh</td>
                        <td className="px-3 py-2">
                          <span className="rounded bg-[#ECFDF5] px-2 py-0.5 text-[11px] font-medium text-[#059669]">
                            {r.constraint_status}
                          </span>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
