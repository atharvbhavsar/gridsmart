import { useState } from "react";
import type { GridSmartApiClient } from "./api/client";
import { AppLayout, type TabId } from "./components/layout/AppLayout";
import { AppStateProvider } from "./context/AppStateContext";
import { DemandForecastingPage } from "./pages/DemandForecastingPage";
import { ModelPerformancePage } from "./pages/ModelPerformancePage";
import { PeakOptimizationPage } from "./pages/PeakOptimizationPage";
import { ReportsPage } from "./pages/ReportsPage";

export function AppShell({ initialTab = "forecasting" }: { initialTab?: TabId }) {
  const [activeTab, setActiveTab] = useState<TabId>(initialTab);

  const handleNavigate = (tab: string) => {
    if (
      tab === "forecasting" ||
      tab === "performance" ||
      tab === "optimization" ||
      tab === "reports"
    ) {
      setActiveTab(tab);
    }
  };

  return (
    <AppLayout activeTab={activeTab} onSelectTab={setActiveTab}>
      {activeTab === "forecasting" && <DemandForecastingPage onNavigate={handleNavigate} />}
      {activeTab === "performance" && <ModelPerformancePage />}
      {activeTab === "optimization" && <PeakOptimizationPage onNavigate={handleNavigate} />}
      {activeTab === "reports" && <ReportsPage />}
    </AppLayout>
  );
}

export default function App({
  customClient,
  initialTab = "forecasting",
}: {
  customClient?: GridSmartApiClient;
  initialTab?: TabId;
}) {
  return (
    <AppStateProvider customClient={customClient}>
      <AppShell initialTab={initialTab} />
    </AppStateProvider>
  );
}
