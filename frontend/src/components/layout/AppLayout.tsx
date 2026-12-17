import { useState, type ReactNode } from "react";
import {
  Activity,
  BarChart3,
  Building2,
  Calendar,
  Cpu,
  FileText,
  Home,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Radio,
  Sliders,
  X,
  type LucideIcon,
} from "lucide-react";
import { useAppState } from "../../context/AppStateContext";

export type EnvironmentMode = "final" | "uci";
export type TabId =
  | "building_overview"
  | "live_monitoring"
  | "meter_room"
  | "flats"
  | "forecasting"
  | "performance"
  | "optimization"
  | "reports";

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

export const FINAL_NAV_ITEMS: NavItem[] = [
  { id: "building_overview", label: "Building Overview", icon: Building2 },
  { id: "live_monitoring", label: "Live Monitoring", icon: Radio },
  { id: "meter_room", label: "Virtual Smart Meter Room", icon: Cpu },
  { id: "flats", label: "Flat Management", icon: Home },
  { id: "forecasting", label: "Demand Forecasting", icon: Activity },
  { id: "performance", label: "Model Performance", icon: BarChart3 },
  { id: "optimization", label: "Peak Optimization", icon: Sliders },
];

export function isTabId(value: string): value is TabId {
  return [...FINAL_NAV_ITEMS, ...NAV_ITEMS].some((item) => item.id === value);
}

export function AppLayout({
  activeTab,
  onSelectTab,
  environmentMode = "uci",
  onChangeEnvironment,
  onLogout,
  children,
}: {
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
  environmentMode?: EnvironmentMode;
  onChangeEnvironment?: (mode: EnvironmentMode) => void;
  onLogout?: () => void;
  children: ReactNode;
}) {
  const { activeForecast } = useAppState();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const navItems = environmentMode === "final" ? FINAL_NAV_ITEMS : NAV_ITEMS;
  const activeLabel = navItems.find((i) => i.id === activeTab)?.label ?? "Workspace";

  return (
    <div className="min-h-screen bg-[#F7F9FC] text-[#0F172A]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-16 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-[#0A3D6B] focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-white"
      >
        Skip to main content
      </a>

      {/* Clean White Top Bar */}
      <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white">
        <div className="flex h-14 items-center justify-between gap-4 px-5">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-label="Toggle navigation sidebar"
              aria-expanded={mobileMenuOpen}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[#E2E8F0] bg-white text-[#334155] transition-colors duration-150 hover:bg-[#F8FAFC] lg:hidden"
            >
              {mobileMenuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>

            <div className="flex items-center gap-2.5">
              <img
                src="/gridsmart-logo.png"
                alt="GridSmart logo"
                className="h-8 w-8 rounded-full object-contain"
              />
              <span className="text-[15.5px] font-bold tracking-[-0.015em] text-[#0F172A]">
                GridSmart
              </span>
              <span className="hidden text-[#CBD5E1] sm:inline" aria-hidden="true">
                /
              </span>
              <span className="hidden text-[13px] font-medium text-[#64748B] sm:inline">
                {environmentMode === "final" ? "GreenView Residency" : "UCI Community"}
              </span>
              <span className="hidden text-[#CBD5E1] sm:inline" aria-hidden="true">
                /
              </span>
              <span className="hidden text-[13px] font-semibold text-[#0F172A] sm:inline">
                {activeLabel}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {environmentMode === "final" && (
              <span className="hidden h-9 items-center gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 text-[12px] font-medium text-[#334155] md:inline-flex">
                <span className="relative flex h-2 w-2" aria-hidden="true">
                  <span className="animate-signal-pulse absolute inline-flex h-full w-full rounded-full bg-[#16A34A]" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-[#15803D]" />
                </span>
                <span>GreenView Residency · 200 Flats</span>
              </span>
            )}
            {onChangeEnvironment && (
              <select
                aria-label="Dataset Environment"
                value={environmentMode}
                onChange={(e) => onChangeEnvironment(e.target.value as EnvironmentMode)}
                className="h-9 rounded-lg border border-[#E2E8F0] bg-white px-3 text-[12.5px] font-medium text-[#0F172A] transition-colors duration-150 focus:border-[#0A3D6B] focus:outline-none"
              >
                <option value="final">GreenView Residency (200 Flats · Final)</option>
                <option value="uci">UCI Community (2012–2026 Historical)</option>
              </select>
            )}
            {environmentMode === "uci" && activeForecast && (
              <div className="hidden h-9 items-center gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 text-[12px] text-[#334155] md:inline-flex">
                <Calendar className="h-3.5 w-3.5 text-[#0A3D6B]" aria-hidden="true" />
                <span className="tabular-nums">{activeForecast.forecast_origin.slice(0, 10)}</span>
              </div>
            )}
            {onLogout && (
              <button
                type="button"
                onClick={onLogout}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 text-[12.5px] font-medium text-[#334155] transition-colors duration-150 hover:bg-[#F8FAFC] hover:text-[#0F172A]"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Sign Out</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <div className="flex min-h-[calc(100vh-3.5rem)]">
        {/* Crisp White Left Sidebar with Deep Navy Active Pill */}
        <aside
          className={`${
            mobileMenuOpen ? "fixed inset-y-14 left-0 z-20 flex w-60 shadow-lg" : "hidden"
          } ${
            sidebarCollapsed ? "lg:w-[68px]" : "lg:w-[228px]"
          } shrink-0 flex-col border-r border-[#E2E8F0] bg-white transition-all duration-200 lg:static lg:flex lg:shadow-none`}
        >
          <div className="hidden items-center justify-between px-3.5 pt-3.5 pb-1 lg:flex">
            {!sidebarCollapsed && (
              <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">
                Operations
              </span>
            )}
            <button
              type="button"
              onClick={() => setSidebarCollapsed((c) => !c)}
              aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="ml-auto inline-flex h-7 w-7 items-center justify-center rounded-md text-[#64748B] transition-colors duration-150 hover:bg-[#F1F5F9] hover:text-[#0F172A]"
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>
          </div>

          {!sidebarCollapsed && environmentMode === "final" && (
            <div className="mx-3 mt-1.5 mb-2 hidden rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 lg:flex lg:items-center lg:gap-2.5">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#E2E8F0] bg-white">
                <Building2 className="h-4 w-4 text-[#0A3D6B]" aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <div className="truncate text-[12.5px] font-semibold text-[#0F172A]">
                  GreenView Reside...
                </div>
                <div className="text-[11px] text-[#64748B]">200 Residential Flats</div>
              </div>
            </div>
          )}

          <nav aria-label="Primary sections" className="flex-1 space-y-1 p-3">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  title={sidebarCollapsed ? item.label : undefined}
                  onClick={() => {
                    onSelectTab(item.id);
                    setMobileMenuOpen(false);
                  }}
                  aria-current={isActive ? "page" : undefined}
                  className={`flex h-10 w-full items-center gap-2.5 rounded-lg px-3 text-left text-[13px] transition-all duration-150 ${
                    isActive
                      ? "bg-[#0A3D6B] font-medium text-white shadow-[0_2px_6px_rgba(10,61,107,0.2)]"
                      : "font-medium text-[#475569] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                  } ${sidebarCollapsed ? "lg:justify-center lg:px-2" : ""}`}
                >
                  <Icon className="h-4 w-4 shrink-0" strokeWidth={1.85} aria-hidden="true" />
                  <span className={sidebarCollapsed ? "lg:hidden" : ""}>{item.label}</span>
                </button>
              );
            })}
          </nav>

          {/* Bottom Solver Online Status Card */}
          {!sidebarCollapsed && environmentMode === "final" && (
            <div className="p-3">
              <div className="flex items-center justify-between rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5">
                <div>
                  <p className="text-[10.5px] font-bold uppercase tracking-[0.06em] text-[#15803D]">
                    SOLVER ONLINE
                  </p>
                  <p className="mt-0.5 text-[11px] leading-snug text-[#64748B]">
                    PuLP / HiGHS active
                  </p>
                </div>
                <span className="h-2 w-2 rounded-full bg-[#16A34A]" aria-hidden="true" />
              </div>
            </div>
          )}
        </aside>

        {/* Main Workspace */}
        <div className="flex min-w-0 flex-1 flex-col">
          <main
            id="main-content"
            key={`${environmentMode}-${activeTab}`}
            className="animate-page-enter mx-auto w-full max-w-[1360px] flex-1 px-6 py-6"
          >
            {children}
          </main>
        </div>
      </div>
    </div>
  );
}
