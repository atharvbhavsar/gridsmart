import { useState } from "react";
import type { GridSmartApiClient } from "./api/client";
import {
  AppLayout,
  isTabId,
  type EnvironmentMode,
  type TabId,
} from "./components/layout/AppLayout";
import { BrandedLoader } from "./components/ui/BrandedLoader";
import { AppStateProvider } from "./context/AppStateContext";
import { DemandForecastingPage } from "./pages/DemandForecastingPage";
import { BuildingOverviewPage } from "./pages/final/BuildingOverviewPage";
import { FinalFlatManagementPage } from "./pages/final/FinalFlatManagementPage";
import { FinalForecastingPage } from "./pages/final/FinalForecastingPage";
import { FinalOptimizationPage } from "./pages/final/FinalOptimizationPage";
import { FinalPerformancePage } from "./pages/final/FinalPerformancePage";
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
  const [isAuthenticated, setIsAuthenticated] = useState(() => {
    if (customClient) return true;
    try {
      return window.sessionStorage.getItem("gridsmart_auth") === "1";
    } catch {
      return false;
    }
  });
  const [signingIn, setSigningIn] = useState(false);

  const handleLogin = () => {
    setSigningIn(true);
    try {
      window.sessionStorage.setItem("gridsmart_auth", "1");
    } catch {
      /* ignore storage restriction */
    }
    window.setTimeout(() => {
      setIsAuthenticated(true);
      setSigningIn(false);
    }, 700);
  };

  const handleLogout = () => {
    try {
      window.sessionStorage.removeItem("gridsmart_auth");
    } catch {
      /* ignore */
    }
    setIsAuthenticated(false);
  };

  if (signingIn) {
    return <BrandedLoader fullscreen label="Signing in to GridSmart..." />;
  }

  if (!isAuthenticated) {
    return <LoginPage onLogin={handleLogin} />;
  }

  return (
    <AppStateProvider customClient={customClient}>
      <AppShell
        initialTab={initialTab}
        initialEnvironment={defaultEnv}
        onLogout={customClient ? undefined : handleLogout}
      />
    </AppStateProvider>
  );
}
