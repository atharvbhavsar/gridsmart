import { Pause, Play, RotateCcw, SkipBack, SkipForward } from "lucide-react";

export type AnimationSpeed = 0.5 | 1 | 2;

export interface SimulationControlsProps {
  isPlaying: boolean;
  hasStarted: boolean;
  isComplete: boolean;
  completedSteps: number;
  totalSteps: number;
  speed: AnimationSpeed;
  onPlayOrResume: () => void;
  onPause: () => void;
  onRestart: () => void;
  onStepForward: () => void;
  onStepBackward: () => void;
  onChangeSpeed: (speed: AnimationSpeed) => void;
  onSeekStep: (step: number) => void;
}

const SPEEDS: AnimationSpeed[] = [0.5, 1, 2];

export function SimulationControls({
  isPlaying,
  hasStarted,
  isComplete,
  completedSteps,
  totalSteps,
  speed,
  onPlayOrResume,
  onPause,
  onRestart,
  onStepForward,
  onStepBackward,
  onChangeSpeed,
  onSeekStep,
}: SimulationControlsProps) {
  const playLabel = isComplete
    ? "Replay Optimization"
    : hasStarted
    ? "Resume"
    : "Play Optimization";

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/80 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {!isPlaying ? (
            <button
              type="button"
              onClick={onPlayOrResume}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-700 px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {playLabel}
            </button>
          ) : (
            <button
              type="button"
              onClick={onPause}
              className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-amber-700 focus:outline-none focus:ring-2 focus:ring-amber-500"
            >
              <Pause className="h-3.5 w-3.5" aria-hidden="true" />
              Pause
            </button>
          )}

          <button
            type="button"
            onClick={onRestart}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            Restart
          </button>

          <button
            type="button"
            disabled={completedSteps <= 0}
            onClick={onStepBackward}
            aria-label="Step Backward"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45"
          >
            <SkipBack className="h-3.5 w-3.5" aria-hidden="true" />
            Back
          </button>

          <button
            type="button"
            disabled={completedSteps >= totalSteps}
            onClick={onStepForward}
            aria-label="Step Forward"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45"
          >
            Forward
            <SkipForward className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        {/* Speed Selector */}
        <div className="flex items-center gap-1.5 text-xs">
          <span className="font-semibold text-slate-600">Speed:</span>
          {SPEEDS.map((spd) => (
            <button
              key={spd}
              type="button"
              onClick={() => onChangeSpeed(spd)}
              aria-pressed={speed === spd}
              className={`rounded-md border px-2.5 py-1 font-semibold transition ${
                speed === spd
                  ? "border-sky-700 bg-sky-700 text-white"
                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
              }`}
            >
              {spd}x
            </button>
          ))}
        </div>
      </div>

      {/* Progress Slider */}
      <div className="space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <label htmlFor="sim-progress-slider" className="font-semibold text-slate-700">
            Result-Animation Playback: Step {completedSteps} of {totalSteps} device groups
          </label>
          <span className="text-[11px] text-slate-500">
            Solver already finished — animating verified schedule transitions
          </span>
        </div>
        <input
          id="sim-progress-slider"
          type="range"
          min={0}
          max={totalSteps}
          step={1}
          value={completedSteps}
          onChange={(e) => onSeekStep(Number(e.target.value))}
          aria-label="Simulation progress slider"
          className="h-2 w-full cursor-pointer accent-sky-700"
        />
      </div>
    </div>
  );
}
