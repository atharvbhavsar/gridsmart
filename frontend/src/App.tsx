import { useState } from "react";
import type { GridSmartApiClient } from "./api/client";
import type { FinalAuthSession } from "./api/finalClient";
import {
  AppLayout,
  isTabId,
  type EnvironmentMode,
  type TabId,
} from "./components/layout/AppLayout";
import { BrandedLoader } from "./components/ui/BrandedLoader";
import { AppStateProvider } from "./context/AppStateContext";
import { GlobalDateProvider } from "./context/GlobalDateContext";
import { DemandForecastingPage } from "./pages/DemandForecastingPage";
import { BuildingOverviewPage } from "./pages/final/BuildingOverviewPage";
import { FinalFlatManagementPage } from "./pages/final/FinalFlatManagementPage";
import { FinalForecastingPage } from "./pages/final/FinalForecastingPage";
import { FinalOptimizationPage } from "./pages/final/FinalOptimizationPage";
import { FinalPerformancePage } from "./pages/final/FinalPerformancePage";
import { LiveMonitoringPage } from "./pages/final/LiveMonitoringPage";
import { ResidentFlatView } from "./pages/final/ResidentFlatView";
import { VirtualMeterRoomPage } from "./pages/final/VirtualMeterRoomPage";
import { LoginPage } from "./pages/LoginPage";
import { ModelPerformancePage } from "./pages/ModelPerformancePage";
import { PeakOptimizationPage } from "./pages/PeakOptimizationPage";
import { ReportsPage } from "./pages/ReportsPage";

export function AppShell({
  initialTab,
  initialEnvironment = "final",
  onLogout,
}: {
  initialTab?: TabId;
  initialEnvironment?: EnvironmentMode;
  onLogout?: () => void;
}) {
  const [environmentMode, setEnvironmentMode] = useState<EnvironmentMode>(initialEnvironment);
  const [activeTab, setActiveTab] = useState<TabId>(
    initialTab ?? (initialEnvironment === "final" ? "building_overview" : "forecasting")
  );

  const handleNavigate = (tab: string) => {
    if (isTabId(tab)) {
      setActiveTab(tab);
    }
  };

  const handleChangeEnvironment = (nextEnv: EnvironmentMode) => {
    setEnvironmentMode(nextEnv);
    setActiveTab(nextEnv === "final" ? "building_overview" : "forecasting");
  };

  return (
    <AppLayout
      activeTab={activeTab}
      onSelectTab={setActiveTab}
      environmentMode={environmentMode}
      onChangeEnvironment={handleChangeEnvironment}
      onLogout={onLogout}
    >
      {environmentMode === "final" ? (
        <>
          {activeTab === "building_overview" && <BuildingOverviewPage />}
          {activeTab === "live_monitoring" && <LiveMonitoringPage />}
          {activeTab === "meter_room" && <VirtualMeterRoomPage />}
          {activeTab === "flats" && <FinalFlatManagementPage />}
          {activeTab === "forecasting" && <FinalForecastingPage onNavigate={handleNavigate} />}
          {activeTab === "performance" && <FinalPerformancePage />}
          {activeTab === "optimization" && <FinalOptimizationPage />}
        </>
      ) : (
        <>
          {activeTab === "forecasting" && <DemandForecastingPage onNavigate={handleNavigate} />}
          {activeTab === "performance" && <ModelPerformancePage />}
          {activeTab === "optimization" && <PeakOptimizationPage onNavigate={handleNavigate} />}
          {activeTab === "reports" && <ReportsPage />}
        </>
      )}
    </AppLayout>
  );
}

export default function App({
  customClient,
  initialTab,
}: {
  customClient?: GridSmartApiClient;
  initialTab?: TabId;
}) {
  const defaultEnv: EnvironmentMode = customClient ? "uci" : "final";
  const [session, setSession] = useState<FinalAuthSession | null>(() => {
    if (customClient) {
      return {
        authenticated: true,
        email: "admin@gridsmart.local",
        role: "admin",
        flat_id: null,
        flat_number: null,
        resident_name: "Administrator",
        session_token: "test",
      };
    }
    try {
      const raw = window.sessionStorage.getItem("gridsmart_session");
      if (raw) return JSON.parse(raw) as FinalAuthSession;
      if (window.sessionStorage.getItem("gridsmart_auth") === "1") {
        return {
          authenticated: true,
          email: "admin@gridsmart.local",
          role: "admin",
          flat_id: null,
          flat_number: null,
          resident_name: "Administrator",
          session_token: "legacy",
        };
      }
      return null;
    } catch {
      return null;
    }
  });
  const [signingIn, setSigningIn] = useState(false);

  const handleLogin = (nextSession: FinalAuthSession) => {
    setSigningIn(true);
    try {
      window.sessionStorage.setItem("gridsmart_auth", "1");
      window.sessionStorage.setItem("gridsmart_session", JSON.stringify(nextSession));
    } catch {
      /* ignore storage restriction */
    }
    window.setTimeout(() => {
      setSession(nextSession);
      setSigningIn(false);
    }, 500);
  };

  const handleLogout = () => {
    try {
      window.sessionStorage.removeItem("gridsmart_auth");
      window.sessionStorage.removeItem("gridsmart_session");
      window.sessionStorage.removeItem("gridsmart_token");
    } catch {
      /* ignore */
    }
    setSession(null);
  };

  if (signingIn) {
    return <BrandedLoader fullscreen label="Signing in to GridSmart..." />;
  }

  if (!session) {
    return <LoginPage onLogin={handleLogin} />;
  }

  if (session.role === "resident" && session.flat_number) {
    return (
      <GlobalDateProvider>
        <ResidentFlatView
          flatNumber={session.flat_number}
          residentName={session.resident_name}
          onLogout={handleLogout}
        />
      </GlobalDateProvider>
    );
  }

  return (
    <GlobalDateProvider>
      <AppStateProvider customClient={customClient}>
        <AppShell
          initialTab={initialTab}
          initialEnvironment={defaultEnv}
          onLogout={customClient ? undefined : handleLogout}
        />
      </AppStateProvider>
    </GlobalDateProvider>
  );
}
