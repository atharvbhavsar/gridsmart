import { useState, type ReactNode } from "react";
import {
  Activity,
  BarChart3,
  Building2,
  Calendar,
  FileText,
  Home,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Sliders,
  X,
  type LucideIcon,
} from "lucide-react";
import { useAppState } from "../../context/AppStateContext";

export type EnvironmentMode = "final" | "uci";
export type TabId =
  | "building_overview"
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

  return (
    <div className="min-h-screen bg-[#F4F7FB] text-[#334155]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-16 focus:top-3 focus:z-50 focus:rounded-[8px] focus:bg-[#0369A1] focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-white"
      >
        Skip to main content
      </a>

      {/* Compact Top Header */}
      <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white">
        <div className="flex h-16 items-center justify-between gap-4 px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-label="Toggle navigation sidebar"
              aria-expanded={mobileMenuOpen}
              className="inline-flex h-[42px] w-[42px] items-center justify-center rounded-[8px] border border-[#E2E8F0] bg-white text-[#334155] transition-colors duration-150 hover:bg-[#F4F7FB] lg:hidden"
            >
              {mobileMenuOpen ? <X className="h-[18px] w-[18px]" /> : <Menu className="h-[18px] w-[18px]" />}
            </button>

            <div className="flex items-center gap-3">
              <img
                src="/gridsmart-logo.png"
                alt="GridSmart logo"
                className="h-9 w-9 rounded-[8px] object-contain"
              />
              <div className="flex items-baseline gap-2">
                <span className="text-[16px] font-semibold tracking-tight text-[#0F172A]">
                  GridSmart
                </span>
                <span className="hidden text-[12px] text-[#64748B] sm:inline">
                  Energy Forecasting &amp; Peak Optimization
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {environmentMode === "final" && (
              <span className="hidden h-[42px] items-center gap-2 rounded-[8px] border border-[#E2E8F0] bg-[#F4F7FB] px-3 text-[12px] font-medium text-[#334155] md:inline-flex">
                <Calendar className="h-[18px] w-[18px] text-[#075985]" aria-hidden="true" />
                <span>GreenView Residency · 200 Flats</span>
              </span>
            )}
            {onChangeEnvironment && (
              <select
                aria-label="Dataset Environment"
                value={environmentMode}
                onChange={(e) => onChangeEnvironment(e.target.value as EnvironmentMode)}
                className="h-[42px] rounded-[8px] border border-[#E2E8F0] bg-white px-3 text-[13px] font-medium text-[#0F172A] transition-colors duration-150 focus:border-[#0369A1]"
              >
                <option value="final">GreenView Residency (200 Flats · Final)</option>
                <option value="uci">UCI Community (2012–2026 Historical)</option>
              </select>
            )}
            {environmentMode === "uci" && activeForecast && (
              <div className="hidden h-[42px] items-center gap-2 rounded-[8px] border border-[#E2E8F0] bg-[#F4F7FB] px-3 text-[12px] text-[#334155] md:inline-flex">
                <Calendar className="h-[18px] w-[18px] text-[#075985]" aria-hidden="true" />
                <span>{activeForecast.forecast_origin.slice(0, 10)}</span>
                <span className="rounded bg-[#E0F2FE] px-2 py-0.5 text-[11px] font-medium text-[#075985]">
                  Historical Replay
                </span>
              </div>
            )}
            {onLogout && (
              <button
                type="button"
                onClick={onLogout}
                className="inline-flex h-[42px] items-center gap-2 rounded-[8px] border border-[#E2E8F0] bg-white px-4 text-[14px] font-semibold text-[#334155] transition-colors duration-150 hover:bg-[#F4F7FB] hover:text-[#0F172A]"
              >
                <LogOut className="h-[18px] w-[18px]" aria-hidden="true" />
                <span className="hidden sm:inline">Sign Out</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <div className="flex min-h-[calc(100vh-3.5rem)]">
        {/* Compact Collapsible Left Sidebar */}
        <aside
          className={`${
            mobileMenuOpen ? "fixed inset-y-14 left-0 z-20 flex w-60 shadow-lg" : "hidden"
          } ${
            sidebarCollapsed ? "lg:w-[68px]" : "lg:w-60"
          } shrink-0 flex-col border-r border-[#E2E8F0] bg-white transition-all duration-200 lg:static lg:flex lg:shadow-none`}
        >
          <div className="hidden items-center justify-end border-b border-[#E2E8F0] px-3 py-2 lg:flex">
            <button
              type="button"
              onClick={() => setSidebarCollapsed((c) => !c)}
              aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="inline-flex h-7 w-7 items-center justify-center rounded-[6px] text-[#64748B] transition-colors duration-150 hover:bg-[#F8FAFC] hover:text-[#0F172A]"
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>
          </div>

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
                  className={`flex h-[42px] w-full items-center gap-3 rounded-[8px] px-3 text-left text-[14px] font-medium transition-colors duration-150 ${
                    isActive
                      ? "bg-[#E0F2FE] font-semibold text-[#075985]"
                      : "text-[#334155] hover:bg-[#F4F7FB] hover:text-[#0F172A]"
                  } ${sidebarCollapsed ? "lg:justify-center lg:px-2" : ""}`}
                >
                  <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.85} aria-hidden="true" />
                  <span className={sidebarCollapsed ? "lg:hidden" : ""}>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </aside>

        {/* Main Content Workspace */}
        <div className="flex min-w-0 flex-1 flex-col">
          <main
            id="main-content"
            className="mx-auto w-full max-w-[1360px] flex-1 p-6"
          >
            {children}
          </main>
        </div>
      </div>
    </div>
  );
}
