import { useState, type FormEvent } from "react";
import { Lock, LogIn, Mail } from "lucide-react";

export function LoginPage({ onLogin }: { onLogin: (email: string) => void }) {
  const [email, setEmail] = useState("admin@gridsmart.local");
  const [password, setPassword] = useState("GridSmart@2026");
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleanEmail = email.trim();
    if (!cleanEmail || !password.trim()) {
      setError("Please enter both email and password.");
      return;
    }
    setError(null);
    onLogin(cleanEmail);
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#F4F7FB] px-4 py-10 text-[#334155]">
      {/* Subtle Architectural Grid Background */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(203, 213, 225, 0.55) 1px, transparent 1px), linear-gradient(to bottom, rgba(203, 213, 225, 0.55) 1px, transparent 1px)",
          backgroundSize: "40px 40px",
        }}
      />
      <div className="relative z-10 grid w-full max-w-[960px] overflow-hidden rounded-[10px] border border-[#E2E8F0] bg-white shadow-[0_2px_10px_rgba(15,23,42,0.06)] lg:grid-cols-12">
        {/* Left Panel: Large Centered GridSmart Logo */}
        <div className="hidden items-center justify-center border-r border-[#E2E8F0] bg-[#F4F7FB] p-12 lg:col-span-6 lg:flex">
          <img
            src="/gridsmart-logo.png"
            alt="GridSmart logo"
            className="h-72 w-72 object-contain"
          />
        </div>

        {/* Right Clean Sign-In Form */}
        <div className="flex flex-col justify-center p-8 sm:p-10 lg:col-span-6">
          <div className="mx-auto w-full max-w-[360px]">
            <div className="flex flex-col items-center text-center lg:items-start lg:text-left">
              <img
                src="/gridsmart-logo.png"
                alt="GridSmart logo"
                className="h-24 w-24 object-contain lg:hidden"
              />
              <h1 className="mt-3 text-[28px] font-semibold tracking-tight text-[#0F172A] lg:mt-0">
                Sign in to GridSmart
              </h1>
              <p className="mt-1 text-[14px] text-[#64748B]">
                Enter your credentials to continue.
              </p>
            </div>

            <form onSubmit={handleSubmit} className="mt-6 space-y-4">
              <div>
                <label
                  htmlFor="login-email"
                  className="block text-[13px] font-medium text-[#334155]"
                >
                  Administrator Email
                </label>
                <div className="relative mt-1.5">
                  <Mail
                    className="pointer-events-none absolute left-3 top-3 h-[18px] w-[18px] text-[#64748B]"
                    aria-hidden="true"
                  />
                  <input
                    id="login-email"
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="admin@gridsmart.local"
                    autoComplete="username"
                    className="h-[42px] w-full rounded-[8px] border border-[#E2E8F0] bg-white pl-10 pr-3 text-[14px] text-[#0F172A] transition-colors duration-150 focus:border-[#0369A1] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="block text-[13px] font-medium text-[#334155]"
                >
                  Password
                </label>
                <div className="relative mt-1.5">
                  <Lock
                    className="pointer-events-none absolute left-3 top-3 h-[18px] w-[18px] text-[#64748B]"
                    aria-hidden="true"
                  />
                  <input
                    id="login-password"
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter password"
                    autoComplete="current-password"
                    className="h-[42px] w-full rounded-[8px] border border-[#E2E8F0] bg-white pl-10 pr-3 text-[14px] text-[#0F172A] transition-colors duration-150 focus:border-[#0369A1] focus:outline-none"
                  />
                </div>
              </div>

              {error && (
                <div
                  role="alert"
                  className="rounded-[8px] border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[13px] text-[#DC2626]"
                >
                  {error}
                </div>
              )}

              <button
                type="submit"
                className="inline-flex h-[42px] w-full items-center justify-center gap-2 rounded-[8px] bg-[#0369A1] px-4 text-[14px] font-semibold text-white transition-colors duration-150 hover:bg-[#075985]"
              >
                <LogIn className="h-[18px] w-[18px]" aria-hidden="true" />
                Sign In
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}
