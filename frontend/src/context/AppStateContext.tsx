import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { apiClient, type GridSmartApiClient } from "../api/client";
import type {
  DatasetSummary,
  ForecastResponse,
  OptimizationResult,
  PeakAnalysisResult,
  ReadyResponse,
} from "../types/api";

export interface AppStateContextValue {
  client: GridSmartApiClient;
  readyState: ReadyResponse | null;
  datasets: DatasetSummary[];
  activeDataset: DatasetSummary | null;
  activeForecast: ForecastResponse | null;
  activePeakAnalysis: PeakAnalysisResult | null;
  activeOptimization: OptimizationResult | null;
  bootLoading: boolean;
  bootError: string | null;
  presentationMode: boolean;
  setPresentationMode: (enabled: boolean) => void;
  refreshBoot: () => Promise<void>;
  setActiveForecastClean: (forecast: ForecastResponse) => void;
  setActivePeakAnalysis: (analysis: PeakAnalysisResult | null) => void;
  setActiveOptimization: (opt: OptimizationResult | null) => void;
}

const AppStateContext = createContext<AppStateContextValue | null>(null);

export function AppStateProvider({
  children,
  customClient,
}: {
  children: React.ReactNode;
  customClient?: GridSmartApiClient;
}) {
  const client = customClient ?? apiClient;
  const [readyState, setReadyState] = useState<ReadyResponse | null>(null);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [activeForecast, setActiveForecast] = useState<ForecastResponse | null>(null);
  const [activePeakAnalysis, setActivePeakAnalysis] = useState<PeakAnalysisResult | null>(null);
  const [activeOptimization, setActiveOptimization] = useState<OptimizationResult | null>(null);
  const [bootLoading, setBootLoading] = useState(true);
  const [bootError, setBootError] = useState<string | null>(null);
  const [presentationMode, setPresentationMode] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const refreshBoot = useCallback(async () => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setBootLoading(true);
    setBootError(null);
    try {
      const [readyRes, dsRes] = await Promise.allSettled([
        client.getReady(ctrl.signal),
        client.getDatasets(20, 0, ctrl.signal),
      ]);
      if (ctrl.signal.aborted) return;

      if (readyRes.status === "fulfilled") {
        setReadyState(readyRes.value);
      }
      if (dsRes.status === "fulfilled") {
        setDatasets(dsRes.value.items);
      } else {
        setBootError(
          dsRes.reason instanceof Error
            ? dsRes.reason.message
            : "Unable to load dataset metadata from backend"
        );
      }
    } catch (err) {
      if (!ctrl.signal.aborted) {
        setBootError(err instanceof Error ? err.message : "Failed to reach backend");
      }
    } finally {
      if (!ctrl.signal.aborted) {
        setBootLoading(false);
      }
    }
  }, [client]);

  useEffect(() => {
    void refreshBoot();
    return () => abortRef.current?.abort();
  }, [refreshBoot]);

  // Changing active forecast invalidates downstream peak & optimization results
  // to prevent stale or conflicting views across pages.
  const setActiveForecastClean = useCallback((forecast: ForecastResponse) => {
    setActiveForecast((prev) => {
      if (!prev || prev.run_id !== forecast.run_id) {
        setActivePeakAnalysis(null);
        setActiveOptimization(null);
      }
      return forecast;
    });
  }, []);

  const activeDataset = datasets[0] ?? null;

  const value = useMemo<AppStateContextValue>(
    () => ({
      client,
      readyState,
      datasets,
      activeDataset,
      activeForecast,
      activePeakAnalysis,
      activeOptimization,
      bootLoading,
      bootError,
      presentationMode,
      setPresentationMode,
      refreshBoot,
      setActiveForecastClean,
      setActivePeakAnalysis,
      setActiveOptimization,
    }),
    [
      client,
      readyState,
      datasets,
      activeDataset,
      activeForecast,
      activePeakAnalysis,
      activeOptimization,
      bootLoading,
      bootError,
      presentationMode,
      refreshBoot,
      setActiveForecastClean,
    ]
  );

  return <AppStateContext.Provider value={value}>{children}</AppStateContext.Provider>;
}

export function useAppState(): AppStateContextValue {
  const ctx = useContext(AppStateContext);
  if (!ctx) {
    throw new Error("useAppState must be used inside AppStateProvider");
  }
  return ctx;
}
