export function BrandedLoader({
  label = "Loading GridSmart...",
  fullscreen = false,
}: {
  label?: string;
  fullscreen?: boolean;
}) {
  const inner = (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-col items-center justify-center gap-4 text-center"
    >
      <div className="relative flex h-20 w-20 items-center justify-center rounded-2xl border border-[#E2E8F0] bg-white p-2.5 shadow-sm">
        <div
          className="absolute -inset-1.5 animate-spin rounded-[20px] border-2 border-[#E2E8F0] border-t-[#075985]"
          style={{ animationDuration: "1.1s" }}
          aria-hidden="true"
        />
        <img
          src="/gridsmart-logo.png"
          alt="GridSmart"
          className="relative h-14 w-14 object-contain"
        />
      </div>
      <div>
        <p className="text-[15px] font-semibold tracking-tight text-[#0F172A]">GridSmart</p>
        <p className="mt-1 text-[13px] text-[#64748B]">{label}</p>
      </div>
    </div>
  );

  if (fullscreen) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#F4F7FB]">
        {inner}
      </div>
    );
  }

  return (
    <div className="flex min-h-[260px] items-center justify-center rounded-[10px] border border-[#E2E8F0] bg-white p-8">
      {inner}
    </div>
  );
}
