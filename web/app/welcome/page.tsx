"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { LAUNCH_GATE_ENABLED } from "@/components/auth-gate";

export default function WelcomePage() {
  return (
    <section className="welcome-shell">
      <div className="welcome-copy">
        <p className="welcome-eyebrow">ExportAlpha</p>
        <h1>Export Alpha</h1>
        <p className="welcome-lead">
          Checks export documents for discrepancies, missing fields, and incentive readiness before filing.
        </p>
        <svg className="welcome-arrow" width="96" height="96" viewBox="0 0 96 96" fill="none" stroke="currentColor" strokeWidth="6" aria-hidden><path d="M12 12 L80 80 M80 30 V80 H30" /></svg>
        <div className="actions">
          <Link href={LAUNCH_GATE_ENABLED ? "/login" : "/"} className="button button-primary">
            Enter workspace <ArrowRight size={15} aria-hidden />
          </Link>
        </div>
        <p className="subtle welcome-note">Demo with synthetic data.</p>
      </div>
    </section>
  );
}
