import { useState, type ReactNode } from "react";
import {
  Activity,
  BarChart3,
  Calendar,
  FileText,
  Menu,
  Sliders,
  X,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useAppState } from "../../context/AppStateContext";

export type TabId = "forecasting" | "performance" | "optimization" | "reports";

interface NavItem {
  id: TabId;
  label: string;
  icon: LucideIcon;
}

export const NAV_ITEMS: NavItem[] = [
  { id: "forecasting", label: "Demand Forecasting", icon: Activity },
  { id: "performance", label: "Model Performance", icon: BarChart3 },
  { id: "optimization", label: "Peak Optimization", icon: Sliders },
  { id: "reports", label: "Results & Reports", icon: FileText },
];

export function isTabId(value: string): value is TabId {
  return NAV_ITEMS.some((item) => item.id === value);
}

export function AppLayout({
  activeTab,
  onSelectTab,
  children,
}: {
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
  children: ReactNode;
}) {
  const { activeForecast } = useAppState();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-16 focus:top-3 focus:z-50 focus:rounded-md focus:bg-[#1D4ED8] focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-white"
      >
        Skip to main content
      </a>

      {/* Top Enterprise Header */}
      <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white">
        <div className="flex h-16 items-center justify-between gap-4 px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-label="Toggle navigation sidebar"
              aria-expanded={mobileMenuOpen}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[#E2E8F0] text-[#334155] hover:bg-[#F8FAFC] lg:hidden"
            >
              {mobileMenuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>

            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#1D4ED8] text-white">
                <Zap className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <span className="block text-[16px] font-semibold leading-tight text-[#0F172A]">
                  GridSmart
                </span>
                <span className="hidden text-[12px] text-[#64748B] sm:block">
                  Energy Forecasting &amp; Peak Optimization
                </span>
              </div>
            </div>
          </div>

          {/* Header Replay Date Indicator */}
          <div className="flex items-center gap-2.5">
            {activeForecast && (
              <div className="hidden items-center gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-[12px] text-[#334155] md:inline-flex">
                <Calendar className="h-3.5 w-3.5 text-[#1D4ED8]" aria-hidden="true" />
                <span>{activeForecast.forecast_origin.slice(0, 10)}</span>
                <span className="rounded bg-[#EFF6FF] px-1.5 py-0.5 text-[11px] font-medium text-[#1D4ED8]">
                  Historical Replay
                </span>
              </div>
            )}
          </div>
        </div>
      </header>

      <div className="flex min-h-[calc(100vh-4rem)]">
        {/* Left Sidebar Navigation */}
        <aside
            className={`${
              mobileMenuOpen ? "fixed inset-y-16 left-0 z-20 block w-64 shadow-lg" : "hidden"
            } w-64 shrink-0 border-r border-[#E2E8F0] bg-white lg:static lg:block lg:shadow-none`}
          >
            <nav aria-label="Primary sections" className="space-y-1 p-4">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const isActive = activeTab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      onSelectTab(item.id);
                      setMobileMenuOpen(false);
                    }}
                    aria-current={isActive ? "page" : undefined}
                    className={`flex w-full items-center gap-3 rounded-lg px-3.5 py-2.5 text-left text-[14px] font-medium transition-colors ${
                      isActive
                        ? "border-l-4 border-[#1D4ED8] bg-[#EFF6FF] text-[#1D4ED8]"
                        : "text-[#334155] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </nav>

            <div className="mt-auto border-t border-[#E2E8F0] p-4 text-[12px] text-[#64748B]">
              <p className="font-medium text-[#334155]">System Provenance</p>
              <p className="mt-1 leading-relaxed">
                311-customer archived hourly demand (2012–2014). Simulated flexible loads and grid
                thresholds are labeled explicitly.
              </p>
            </div>
          </aside>

        {/* Main Content Workspace */}
        <div className="flex min-w-0 flex-1 flex-col">
          <main
            id="main-content"
            className="mx-auto w-full max-w-[1280px] flex-1 px-4 py-6 sm:px-8 sm:py-8"
          >
            {children}
          </main>

          <footer className="border-t border-[#E2E8F0] bg-white px-4 py-4 text-[12px] text-[#64748B] sm:px-8">
            <div className="mx-auto flex max-w-[1280px] flex-col justify-between gap-2 sm:flex-row sm:items-center">
              <p>GridSmart — Energy Demand Forecasting &amp; Peak Load Optimization Platform</p>
              <p>Display Units: MW / MWh (aggregate) · kW / kWh (device level)</p>
            </div>
          </footer>
        </div>
      </div>
    </div>
  );
}
