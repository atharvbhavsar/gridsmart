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
      <div className="relative flex h-16 w-16 items-center justify-center rounded-xl border border-[#E4E4E7] bg-white p-2">
        <div
          className="absolute -inset-1.5 animate-spin rounded-[14px] border-2 border-[#E4E4E7] border-t-[#0F4C81]"
          style={{ animationDuration: "1s" }}
          aria-hidden="true"
        />
        <img
          src="/gridsmart-logo.png"
          alt="GridSmart"
          className="relative h-11 w-11 object-contain"
        />
      </div>
      <div>
        <p className="text-[14px] font-semibold tracking-tight text-[#09090B]">GridSmart</p>
        <p className="mt-0.5 text-[12.5px] text-[#71717A]">{label}</p>
      </div>
    </div>
  );

  if (fullscreen) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#F8F9FA]">
        {inner}
      </div>
    );
  }

  return (
    <div className="flex min-h-[240px] items-center justify-center rounded-lg border border-[#E4E4E7] bg-white p-8">
      {inner}
    </div>
  );
}
