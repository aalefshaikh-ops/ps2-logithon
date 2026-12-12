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
