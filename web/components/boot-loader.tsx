"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { usePathname } from "next/navigation";
import { useMotionDisabled } from "@/components/ui";

type BootPhase = "hidden" | "active" | "fading";

const BOOT_KEY = "xp-booted";
const SLABS = ["PO", "CI", "PL", "SI", "SB"] as const;

const listeners = new Set<() => void>();
let currentPhase: BootPhase | null = null;

function shouldSkipBoot(): boolean {
  if (typeof window === "undefined") return true;
  if (process.env.NEXT_PUBLIC_SHOW_BOOT === "false") return true;
  if (navigator.webdriver === true) return true;
  if (new URLSearchParams(window.location.search).get("noboot") === "1") return true;
  try {
    if (window.sessionStorage.getItem(BOOT_KEY) === "1") return true;
  } catch {
    /* ignore storage errors */
  }
  return false;
}

function setPhase(next: BootPhase) {
  if (currentPhase === next) return;
  currentPhase = next;
  listeners.forEach(fn => fn());
}

function markBooted() {
  try {
    window.sessionStorage.setItem(BOOT_KEY, "1");
  } catch {
    /* ignore */
  }
}

function subscribeBoot(onChange: () => void) {
  listeners.add(onChange);
  return () => {
    listeners.delete(onChange);
  };
}

function getBootSnapshot(): BootPhase {
  if (currentPhase === null) {
    currentPhase = shouldSkipBoot() ? "hidden" : "active";
  }
  return currentPhase;
}

function getServerBootSnapshot(): BootPhase {
  return "hidden";
}

export function BootLoader() {
  const phase = useSyncExternalStore(subscribeBoot, getBootSnapshot, getServerBootSnapshot);
  const reduced = useMotionDisabled();

  useEffect(() => {
    if (phase !== "active") return;
    markBooted();

    let minTimer: ReturnType<typeof setTimeout> | null = null;
    let maxTimer: ReturnType<typeof setTimeout> | null = null;
    let fadeTimer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    const finish = () => {
      if (!cancelled) setPhase("hidden");
    };

    const startFade = () => {
      if (cancelled || currentPhase !== "active") return;
      setPhase("fading");
      fadeTimer = setTimeout(finish, 300);
    };

    const skipNow = () => {
      if (cancelled) return;
      if (minTimer) clearTimeout(minTimer);
      if (maxTimer) clearTimeout(maxTimer);
      if (fadeTimer) clearTimeout(fadeTimer);
      markBooted();
      setPhase("hidden");
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Tab" || event.metaKey || event.ctrlKey || event.altKey) return;
      skipNow();
    };

    window.addEventListener("keydown", onKeyDown);

    if (reduced) {
      minTimer = setTimeout(startFade, 400);
    } else {
      let minElapsed = false;
      let fontsReady = !document.fonts;

      minTimer = setTimeout(() => {
        minElapsed = true;
        if (fontsReady) startFade();
      }, 1400);

      maxTimer = setTimeout(() => {
        startFade();
      }, 1500);

      if (document.fonts?.ready) {
        document.fonts.ready.then(() => {
          fontsReady = true;
          if (minElapsed) startFade();
        }).catch(() => {
          fontsReady = true;
          if (minElapsed) startFade();
        });
      }
    }

    return () => {
      cancelled = true;
      window.removeEventListener("keydown", onKeyDown);
      if (minTimer) clearTimeout(minTimer);
      if (maxTimer) clearTimeout(maxTimer);
      if (fadeTimer) clearTimeout(fadeTimer);
    };
  }, [phase, reduced]);

  if (phase === "hidden") return null;

  return (
    <div
      className={`boot-overlay${phase === "fading" ? " boot-overlay-fading" : ""}`}
      aria-hidden="true"
      onClick={() => {
        markBooted();
        setPhase("hidden");
      }}
    >
      <div className="boot-content">
        {reduced ? (
          <div className="boot-reduced-logo">
            <svg width="36" height="36" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <rect x="2" y="2" width="20" height="20" rx="5" fill="var(--color-accent-soft)" stroke="var(--cyan)" strokeWidth="1.75" />
              <path d="M7.5 12h8.5m0 0-3.25-3.25M16 12l-3.25 3.25" stroke="var(--cyan)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <span className="boot-reduced-title">Export Alpha</span>
          </div>
        ) : (
          <div className="boot-stage">
            <div className="boot-stack">
              {SLABS.map((label, index) => (
                <div
                  key={label}
                  className={`boot-slab boot-slab-${index}`}
                >
                  <span>{label}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        {!reduced && (
          <div className="boot-bar">
            <div className="boot-bar-sweep" />
          </div>
        )}
        <p className="boot-label">Preparing workspace</p>
        <p className="boot-hint">Press any key to skip</p>
      </div>
    </div>
  );
}

export function RouteProgressBar() {
  const pathname = usePathname();
  const [nav, setNav] = useState<{ path: string; tick: number }>({ path: pathname, tick: 0 });
  if (nav.path !== pathname) {
    setNav({ path: pathname, tick: nav.tick + 1 });
  }
  if (nav.tick === 0) return null;
  return (
    <div key={nav.tick} className="route-progress" aria-hidden="true">
      <div className="route-progress-fill" />
    </div>
  );
}
