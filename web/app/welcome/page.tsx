"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { LAUNCH_GATE_ENABLED } from "@/components/auth-gate";

export default function WelcomePage() {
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
    </section>
  );
}
