import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Clock, Pause, Play, RotateCcw } from "lucide-react";
import type { OptimizationResult } from "../../types/api";
import { formatMw } from "../../utils/formatting";
import { DeviceOperatingStatus } from "./DeviceOperatingStatus";
import { computeHourlyPlaybackState, type DayPlaybackSide } from "./simulationEngine";

function PlaybackSidePanel({
  title,
  accent,
  side,
  capacityKw,
}: {
  title: string;
  accent: "before" | "after";
  side: DayPlaybackSide;
  capacityKw: number | null;
}) {
  const borderCls =
    accent === "before" ? "border-orange-200 bg-orange-50/30" : "border-emerald-200 bg-emerald-50/30";
  const headerBadgeCls =
    accent === "before"
      ? "bg-orange-100 text-orange-900"
      : "bg-emerald-100 text-emerald-900";

  return (
    <div className={`space-y-3 rounded-xl border p-4 ${borderCls}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-slate-900">{title}</h3>
        <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${headerBadgeCls}`}>
          Total: {formatMw(side.totalKw)}
        </span>
      </div>

      <div className="grid grid-cols-3 gap-2 rounded-lg border border-slate-200 bg-white p-2.5 text-xs">
        <div>
          <span className="block text-[10px] uppercase text-slate-500">Background</span>
          <strong className="text-slate-800">{formatMw(side.backgroundKw)}</strong>
        </div>
        <div>
          <span className="block text-[10px] uppercase text-slate-500">Flexible</span>
          <strong className="text-sky-800">{formatMw(side.flexibleKw)}</strong>
        </div>
        <div>
          <span className="block text-[10px] uppercase text-slate-500">Total Load</span>
          <strong className="text-slate-900">{formatMw(side.totalKw)}</strong>
        </div>
      </div>

      {capacityKw !== null && side.utilizationPct !== null && (
        <div
          className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
            side.exceedsCapacity
              ? "border-rose-300 bg-rose-50 text-rose-900"
              : "border-slate-200 bg-white text-slate-700"
          }`}
        >
          <span className="inline-flex items-center gap-1.5 font-semibold">
            {side.exceedsCapacity && (
              <AlertTriangle className="h-3.5 w-3.5 text-rose-700" aria-hidden="true" />
            )}
            Grid Capacity Utilization ({formatMw(capacityKw)} limit):
          </span>
          <strong>{side.utilizationPct.toFixed(1)}%</strong>
        </div>
      )}

      <div className="space-y-2">
        {side.categories.map((cat) => (
          <DeviceOperatingStatus key={cat.category} status={cat} />
        ))}
      </div>
    </div>
  );
}

export function DailyPlaybackSimulator({ result }: { result: OptimizationResult }) {
  const [hour, setHour] = useState<number>(18);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);

  // Reset hour on new optimization run
  useEffect(() => {
    setIsPlaying(false);
    setHour(0);
  }, [result.optimization_id]);

  // Automatic 24h playback timer
  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setTimeout(() => {
      setHour((prev) => {
        if (prev >= 23) {
          setIsPlaying(false);
          return 23;
        }
        return prev + 1;
      });
    }, 900);
    return () => window.clearTimeout(timer);
  }, [hour, isPlaying]);

  const playback = useMemo(() => computeHourlyPlaybackState(result, hour), [result, hour]);

  return (
    <section
      aria-label="Simulate a Complete Day"
      className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Simulate a Complete Day</h2>
          <p className="mt-0.5 text-sm text-slate-600">
            Scrub through any hour from 00:00 to 23:00 to compare Before vs After Optimization side
            by side.
          </p>
        </div>

        <div className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm font-bold text-slate-900">
          <Clock className="h-4 w-4 text-sky-700" aria-hidden="true" />
          <span>Simulated Time: {playback.timeLabel}</span>
        </div>
      </div>

      {/* Time Controls */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3.5">
        {!isPlaying ? (
          <button
            type="button"
            onClick={() => {
              if (hour >= 23) setHour(0);
              setIsPlaying(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-700 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-sky-800"
          >
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            Play 24h Day
          </button>
        ) : (
          <button
            type="button"
            onClick={() => setIsPlaying(false)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-amber-700"
          >
            <Pause className="h-3.5 w-3.5" aria-hidden="true" />
            Pause Day
          </button>
        )}

        <button
          type="button"
          onClick={() => {
            setIsPlaying(false);
            setHour(0);
          }}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
        >
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          00:00
        </button>

        <div className="min-w-[200px] flex-1">
          <input
            type="range"
            min={0}
            max={23}
            step={1}
            value={hour}
            onChange={(e) => {
              setIsPlaying(false);
              setHour(Number(e.target.value));
            }}
            aria-label="Daily playback hour slider"
            className="h-2 w-full cursor-pointer accent-sky-700"
          />
          <div className="mt-1 flex justify-between text-[10px] font-medium text-slate-500">
            <span>00:00</span>
            <span>06:00</span>
            <span>12:00</span>
            <span>18:00</span>
            <span>23:00</span>
          </div>
        </div>
      </div>

      {/* Side-by-side Before vs After */}
      <div className="grid gap-4 lg:grid-cols-2">
        <PlaybackSidePanel
          title="Before Optimization"
          accent="before"
          side={playback.before}
          capacityKw={playback.capacityKw}
        />
        <PlaybackSidePanel
          title="After Optimization"
          accent="after"
          side={playback.after}
          capacityKw={playback.capacityKw}
        />
      </div>
    </section>
  );
}
