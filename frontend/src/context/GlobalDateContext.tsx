import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

const STORAGE_KEY = "gridsmart_selected_date";
export const DEFAULT_GLOBAL_DATE = "2026-12-10";
export const MIN_GLOBAL_DATE = "2024-01-08";
export const MAX_GLOBAL_DATE = "2028-12-31";

export function addDaysIso(isoDate: string, days: number): string {
  const [y = 2026, m = 12, d = 10] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  dt.setUTCDate(dt.getUTCDate() + days);
  return dt.toISOString().slice(0, 10);
}

function isValidIsoDate(val: string | null): val is string {
  if (!val || !/^\d{4}-\d{2}-\d{2}$/.test(val)) return false;
  return val >= MIN_GLOBAL_DATE && val <= MAX_GLOBAL_DATE;
}

function readStoredDate(): string {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (isValidIsoDate(raw)) return raw;
  } catch {
    /* ignore storage restriction */
  }
  return DEFAULT_GLOBAL_DATE;
}

interface GlobalDateContextValue {
  selectedDate: string;
  setSelectedDate: (date: string) => void;
  forecastTargetDate: string;
  minDate: string;
  maxDate: string;
}

const GlobalDateContext = createContext<GlobalDateContextValue | null>(null);

export function GlobalDateProvider({ children }: { children: ReactNode }) {
  const [selectedDate, setSelectedDateState] = useState<string>(() => readStoredDate());

  const setSelectedDate = useCallback((nextDate: string) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(nextDate)) return;
    setSelectedDateState(nextDate);
    try {
      window.localStorage.setItem(STORAGE_KEY, nextDate);
    } catch {
      /* ignore storage restriction */
    }
  }, []);

  return (
    <GlobalDateContext.Provider
      value={{
        selectedDate,
        setSelectedDate,
        forecastTargetDate: addDaysIso(selectedDate, 1),
        minDate: MIN_GLOBAL_DATE,
        maxDate: MAX_GLOBAL_DATE,
      }}
    >
      {children}
    </GlobalDateContext.Provider>
  );
}

export function useGlobalDate(): GlobalDateContextValue {
  const ctx = useContext(GlobalDateContext);
  if (!ctx) {
    throw new Error("useGlobalDate must be used within a GlobalDateProvider");
  }
  return ctx;
}
