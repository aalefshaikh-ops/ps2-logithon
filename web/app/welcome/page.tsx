"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { ArrowRight } from "lucide-react";
import { LAUNCH_GATE_ENABLED } from "@/components/auth-gate";
import { useMotionDisabled } from "@/components/ui";

const LaunchGlobe = dynamic(() => import("@/components/launch-globe"), {
  ssr: false,
  loading: () => <div className="globe-fallback" aria-hidden="true" />,
});

export default function WelcomePage() {
  const reduced = useMotionDisabled();
  const globeWrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = globeWrapRef.current;
    if (!el || reduced) {
      if (el) el.style.opacity = "1";
      return;
    }
    let rafId = 0;
    const apply = () => {
      rafId = 0;
      const ratio = Math.max(0.25, 1 - window.scrollY / 480);
      el.style.opacity = String(ratio);
    };
    const onScroll = () => {
      if (!rafId) rafId = window.requestAnimationFrame(apply);
    };
    apply();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      window.removeEventListener("scroll", onScroll);
    };
  }, [reduced]);

  return (
    <section className="welcome-shell">
      <div className="welcome-copy">
        <p className="welcome-eyebrow">ExportAlpha</p>
        <h1>From conversation to compliance.</h1>
        <p className="welcome-lead">
          Checks export documents for discrepancies, missing fields, and incentive readiness before filing.
        </p>
        <div className="actions">
          <Link href={LAUNCH_GATE_ENABLED ? "/login" : "/"} className="button button-primary">
            Enter workspace <ArrowRight size={15} aria-hidden />
          </Link>
        </div>
        <p className="subtle welcome-note">Demo with synthetic data.</p>
      </div>
      <div ref={globeWrapRef} className="welcome-globe-wrap">
        <LaunchGlobe />
      </div>
    </section>
  );
}
