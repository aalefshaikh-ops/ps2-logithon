"use client";

export default function Error({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="px-5 py-6">
      <h1 className="text-[15px] font-semibold text-ink">This screen failed to render.</h1>
      <p className="mt-1 text-[12px] text-muted">Reload the screen. If it fails again, check the API.</p>
      <button
        type="button"
        onClick={reset}
        className="mt-3 rounded-sm bg-accent px-2.5 py-1 text-[12px] font-medium text-white hover:opacity-90"
      >
        Retry
      </button>
    </div>
  );
}
