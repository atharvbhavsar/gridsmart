import { useEffect, useMemo, useState } from "react";
import type { OptimizationResult } from "../../types/api";
import { AnimatedDemandChart } from "./AnimatedDemandChart";
import { DeviceShiftTimeline } from "./DeviceShiftTimeline";
import { SimulationControls, type AnimationSpeed } from "./SimulationControls";
import { SimulationMetrics } from "./SimulationMetrics";
import { buildShiftSteps, computeSimulationState } from "./simulationEngine";

export function OptimizationSimulation({ result }: { result: OptimizationResult }) {
  const steps = useMemo(() => buildShiftSteps(result), [result]);
  const [completedSteps, setCompletedSteps] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [speed, setSpeed] = useState<AnimationSpeed>(1);
  const [reducedMotion, setReducedMotion] = useState<boolean>(false);

  // Detect prefers-reduced-motion accessibility preference
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReducedMotion(mq.matches);
    const onChange = (ev: MediaQueryListEvent) => setReducedMotion(ev.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  // Reset playback state cleanly whenever a new optimization run arrives
  useEffect(() => {
    setCompletedSteps(0);
    setIsPlaying(false);
  }, [result.optimization_id]);

  // Playback timer with clean cancellation on pause, completion, or unmount
  useEffect(() => {
    if (!isPlaying) return;
    if (completedSteps >= steps.length) {
      setIsPlaying(false);
      return;
    }
    const baseMs = reducedMotion ? 900 : 1200;
    const delayMs = Math.round(baseMs / speed);
    const timerId = window.setTimeout(() => {
      setCompletedSteps((prev) => {
        const next = Math.min(prev + 1, steps.length);
        if (next >= steps.length) {
          setIsPlaying(false);
        }
        return next;
      });
    }, delayMs);
    return () => window.clearTimeout(timerId);
  }, [completedSteps, isPlaying, reducedMotion, speed, steps.length]);

  const simState = useMemo(
    () => computeSimulationState(result, steps, completedSteps),
    [result, steps, completedSteps]
  );

  const handlePlayOrResume = () => {
    if (completedSteps >= steps.length) {
      setCompletedSteps(0);
    }
    setIsPlaying(true);
  };

  const handleRestart = () => {
    setIsPlaying(false);
    setCompletedSteps(0);
  };

  const handleStepForward = () => {
    setIsPlaying(false);
    setCompletedSteps((prev) => Math.min(prev + 1, steps.length));
  };

  const handleStepBackward = () => {
    setIsPlaying(false);
    setCompletedSteps((prev) => Math.max(prev - 1, 0));
  };

  const handleSeekStep = (step: number) => {
    setIsPlaying(false);
    setCompletedSteps(Math.max(0, Math.min(step, steps.length)));
  };

  return (
    <section
      aria-label="Watch How Optimization Works"
      className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div>
        <h2 className="text-lg font-bold text-slate-900">Watch How Optimization Works</h2>
        <p className="mt-0.5 text-sm text-slate-600">
          Step-by-step playback showing how the MILP solver shifts flexible devices out of peak
          hours to flatten total electricity demand.
        </p>
      </div>

      <SimulationControls
        isPlaying={isPlaying}
        hasStarted={completedSteps > 0}
        isComplete={completedSteps >= steps.length && steps.length > 0}
        completedSteps={completedSteps}
        totalSteps={steps.length}
        speed={speed}
        onPlayOrResume={handlePlayOrResume}
        onPause={() => setIsPlaying(false)}
        onRestart={handleRestart}
        onStepForward={handleStepForward}
        onStepBackward={handleStepBackward}
        onChangeSpeed={setSpeed}
        onSeekStep={handleSeekStep}
      />

      <SimulationMetrics simState={simState} result={result} />

      <AnimatedDemandChart result={result} simState={simState} />

      <DeviceShiftTimeline
        steps={steps}
        completedSteps={completedSteps}
        activeStep={simState.activeStep}
        reducedMotion={reducedMotion}
      />
    </section>
  );
}
