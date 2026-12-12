"use client";
import {useEffect, useState} from "react";

export function useData<T>(load: () => Promise<T>) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ loader: typeof load; attempt: number; data?: T; error?: string }>();
  useEffect(() => {
    let active = true;
    load().then(data => { if (active) setResult({loader:load, attempt, data}); })
      .catch((error: unknown) => { if (active) setResult({loader:load, attempt, error:error instanceof Error ? error.message : "Something went wrong."}); });
    return () => { active = false; };
  }, [load, attempt]);
  const current = result?.loader === load && result.attempt === attempt ? result : undefined;
  return { data: current?.data, error: current?.error, loading: !current, reload: () => setAttempt(a => a + 1) };
}

/** Like useData but keeps showing the last good data while it refetches (interval + window focus). */
export function useLiveData<T>(load: () => Promise<T>, intervalMs = 15000) {
  const [state, setState] = useState<{ data?: T; error?: string; loaded: boolean }>({ loaded: false });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let active = true;
    const run = () => load().then(data => { if (active) setState({ data, loaded: true }); })
      .catch((error: unknown) => { if (active) setState(prev => ({ data: prev.data, loaded: true,
        error: error instanceof Error ? error.message : "Something went wrong." })); });
    run();
    const timer = setInterval(run, intervalMs);
    const onVisible = () => { if (document.visibilityState === "visible") run(); };
    window.addEventListener("focus", run);
    document.addEventListener("visibilitychange", onVisible);
    return () => { active = false; clearInterval(timer); window.removeEventListener("focus", run);
      document.removeEventListener("visibilitychange", onVisible); };
  }, [load, intervalMs, tick]);
  return { data: state.data, error: state.error, loading: !state.loaded, reload: () => setTick(t => t + 1) };
}

/** Current time that re-renders every `ms`; keeps render pure (no Date.now() in components). */
export function useNow(ms = 30000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), ms); return () => clearInterval(t); }, [ms]);
  return now;
}
