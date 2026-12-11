import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

const STORAGE_KEY = "gridsmart_selected_date";
export const DEFAULT_GLOBAL_DATE = "2026-05-15";
export const MIN_GLOBAL_DATE = "2024-01-08";
export const MAX_GLOBAL_DATE = "2028-12-31";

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
