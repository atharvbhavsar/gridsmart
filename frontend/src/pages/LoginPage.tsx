import { useState, type FormEvent } from "react";
import { Building2, Eye, EyeOff, Home, Lock, LogIn, Mail } from "lucide-react";
import { finalApi, type FinalAuthSession } from "../api/finalClient";

export function LoginPage({ onLogin }: { onLogin: (session: FinalAuthSession) => void }) {
  const [loginMode, setLoginMode] = useState<"resident" | "admin">("resident");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleModeSwitch = (mode: "resident" | "admin") => {
    setLoginMode(mode);
    setError(null);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleanInput = email.trim();
    if (!cleanInput || !password) {
      setError(
        loginMode === "resident"
          ? "Please enter both your flat number and password."
          : "Please enter both administrator email and password."
      );
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res =
        loginMode === "resident"
          ? await finalApi.residentLogin(cleanInput, password)
          : await finalApi.login(cleanInput, password, "admin");
      try {
        window.sessionStorage.setItem("gridsmart_token", res.session_token);
      } catch {
        /* ignore storage restriction */
      }
      onLogin(res);
    } catch {
      setError(
        loginMode === "resident"
          ? "Invalid flat number or password. Please verify your credentials."
          : "Invalid administrator email or password. Please verify your credentials."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#F8F9FA] px-4 py-10 text-[#18181B]">
      {/* Subtle Drifting Architectural Grid */}
      <div
        aria-hidden="true"
        className="animate-grid-drift pointer-events-none absolute inset-0"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(15, 76, 129, 0.06) 1px, transparent 1px), linear-gradient(to bottom, rgba(15, 76, 129, 0.06) 1px, transparent 1px)",
          backgroundSize: "40px 40px",
        }}
      />
      <div className="animate-page-enter relative z-10 grid w-full max-w-[920px] overflow-hidden rounded-lg border border-[#E2E8F0] bg-white shadow-[0_12px_36px_rgba(15,23,42,0.08)] lg:grid-cols-12">
        {/* Left Panel: Clean Sign-In Form */}
        <div className="flex flex-col justify-center p-8 sm:p-10 lg:col-span-6">
          <div className="mx-auto w-full max-w-[350px]">
            <div className="flex flex-col items-start">
              <img
                src="/gridsmart-logo.png"
                alt="GridSmart logo"
                className="mb-4 h-12 w-12 object-contain lg:hidden"
              />
              <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#0A3D6B]">
                Energy Operations Console
              </span>
              <h1 className="mt-1 text-[22px] font-semibold tracking-[-0.02em] text-[#09090B]">
                Sign in to GridSmart
              </h1>
              <p className="mt-1 text-[13px] text-[#71717A]">
                {loginMode === "resident"
                  ? "Access your flat's electricity consumption, 24h forecast, and appliance schedules."
                  : "Building-wide monitoring, forecasting, MILP optimization, and flat management."}
              </p>
            </div>

            <div
              role="tablist"
              aria-label="Login account type"
              className="mt-5 grid grid-cols-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={loginMode === "resident"}
                onClick={() => handleModeSwitch("resident")}
                className={`inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-[12.5px] font-medium transition-colors ${
                  loginMode === "resident"
                    ? "bg-white text-[#0A3D6B] shadow-sm"
                    : "text-[#64748B] hover:text-[#0F172A]"
                }`}
              >
                <Home className="h-3.5 w-3.5" aria-hidden="true" />
                Resident Login
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={loginMode === "admin"}
                onClick={() => handleModeSwitch("admin")}
                className={`inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-[12.5px] font-medium transition-colors ${
                  loginMode === "admin"
                    ? "bg-white text-[#0A3D6B] shadow-sm"
                    : "text-[#64748B] hover:text-[#0F172A]"
                }`}
              >
                <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
                Administrator
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-5 space-y-4">
              <div>
                <label
                  htmlFor="login-email"
                  className="block text-[12.5px] font-medium text-[#3F3F46]"
                >
                  {loginMode === "resident" ? "Flat Number (or Registered Email)" : "Administrator Email"}
                </label>
                <div className="relative mt-1.5">
                  {loginMode === "resident" ? (
                    <Home
                      className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#A1A1AA]"
                      aria-hidden="true"
                    />
                  ) : (
                    <Mail
                      className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#A1A1AA]"
                      aria-hidden="true"
                    />
                  )}
                  <input
                    id="login-email"
                    type={loginMode === "admin" ? "email" : "text"}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder={
                      loginMode === "resident" ? "e.g. 101, 305, 2010" : "admin@gridsmart.local"
                    }
                    autoComplete="username"
                    className="h-[38px] w-full rounded-md border border-[#E4E4E7] bg-white pl-9 pr-3 text-[13px] text-[#18181B] transition-colors duration-150 focus:border-[#0F4C81] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="block text-[12.5px] font-medium text-[#3F3F46]"
                >
                  Password
                </label>
                <div className="relative mt-1.5">
                  <Lock
                    className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#A1A1AA]"
                    aria-hidden="true"
                  />
                  <input
                    id="login-password"
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter password"
                    autoComplete="current-password"
                    className="h-[38px] w-full rounded-md border border-[#E4E4E7] bg-white pl-9 pr-9 text-[13px] text-[#18181B] transition-colors duration-150 focus:border-[#0F4C81] focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-2 inline-flex h-5 w-5 items-center justify-center rounded text-[#71717A] hover:text-[#18181B]"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              {error && (
                <div
                  role="alert"
                  className="rounded-md border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12.5px] text-[#B91C1C]"
                >
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="inline-flex h-[40px] w-full items-center justify-center gap-2 rounded-lg bg-[#0A3D6B] px-4 text-[13px] font-medium text-white shadow-[0_1px_2px_rgba(10,61,107,0.2)] transition-all duration-150 hover:-translate-y-[0.5px] hover:bg-[#082F54] hover:shadow-[0_4px_12px_rgba(10,61,107,0.25)] active:translate-y-0 active:scale-[0.985] disabled:opacity-50"
              >
                <LogIn className="h-4 w-4" aria-hidden="true" />
                {submitting ? "Verifying..." : "Sign In"}
              </button>
            </form>
          </div>
        </div>

        {/* Right Panel: Clean Centered Logo */}
        <div className="hidden items-center justify-center border-l border-[#E4E4E7] bg-[#F4F4F5] p-12 lg:col-span-6 lg:flex">
          <img
            src="/gridsmart-logo.png"
            alt="GridSmart logo"
            className="h-64 w-64 object-contain"
          />
        </div>
      </div>
    </div>
  );
}
