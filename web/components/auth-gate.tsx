"use client";

import { useEffect, useSyncExternalStore, type ReactNode } from "react";
import { useRouter } from "next/navigation";

const SESSION_KEY = "xp-session";
// Demo access stays open by default so judges can reach Queue and shipment routes without a login blocker.
export const LAUNCH_GATE_ENABLED = false;

const listeners = new Set<() => void>();

function notify() {
  listeners.forEach(fn => fn());
}

function subscribeSession(onChange: () => void) {
  listeners.add(onChange);
  window.addEventListener("storage", onChange);
  return () => {
    listeners.delete(onChange);
    window.removeEventListener("storage", onChange);
  };
}

function getClientSession(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const value = window.sessionStorage.getItem(SESSION_KEY)?.trim();
    return value ? value : null;
  } catch {
    return null;
  }
}

function getServerSession(): string | null | undefined {
  return undefined;
}

export function useDemoSession(): string | null | undefined {
  return useSyncExternalStore(subscribeSession, getClientSession, getServerSession);
}

export function saveDemoSession(operatorName: string) {
  const clean = operatorName.trim() || "Export desk";
  try {
    window.sessionStorage.setItem(SESSION_KEY, clean);
  } catch {
    /* ignore storage errors */
  }
  notify();
}

export function clearDemoSession() {
  try {
    window.sessionStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore storage errors */
  }
  notify();
}

export function AuthGate({ children }: { children: ReactNode }) {
  const router = useRouter();
  const session = useDemoSession();

  useEffect(() => {
    if (!LAUNCH_GATE_ENABLED) return;
    if (session === null) {
      router.replace("/welcome");
    }
  }, [session, router]);

  if (!LAUNCH_GATE_ENABLED) return <>{children}</>;
  if (!session) return null;
  return <>{children}</>;
}
