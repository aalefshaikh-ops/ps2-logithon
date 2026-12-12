"use client";

import type { FormEvent } from "react";
import { useRouter } from "next/navigation";
import { saveDemoSession } from "@/components/auth-gate";
import { Button, Card } from "@/components/ui";

export default function LoginPage() {
  const router = useRouter();

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const raw = String(new FormData(event.currentTarget).get("operator") ?? "").trim();
    saveDemoSession(raw || "Export desk");
    router.push("/");
  }

  return (
    <div className="login-wrap">
      <Card className="login-card" tilt>
        <div className="brand login-brand">
          <svg className="brand-mark" width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <rect x="2" y="2" width="20" height="20" rx="5" fill="var(--color-accent-soft)" stroke="var(--color-accent)" strokeWidth="1.75" />
            <path d="M7.5 12h8.5m0 0-3.25-3.25M16 12l-3.25 3.25" stroke="var(--color-accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className="brand-pro">XportPRO</span>
          <span className="brand-sep" aria-hidden="true">/</span>
          <strong className="brand-sub">ExportAlpha</strong>
        </div>
        <h1>Workspace entry</h1>
        <form className="stack" onSubmit={onSubmit}>
          <label className="form-field">
            Operator name
            <input
              className="input"
              name="operator"
              defaultValue="Export desk"
              maxLength={80}
              required
              autoFocus
            />
          </label>
          <Button type="submit" variant="primary">Continue</Button>
        </form>
        <p className="subtle login-note">Demo with synthetic data. No account needed.</p>
      </Card>
    </div>
  );
}
