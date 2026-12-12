"use client";
import {createContext, useCallback, useContext, useMemo, useState, type ReactNode} from "react";
import {X} from "lucide-react";

type Tone = "success" | "danger" | "info";
interface Toast { id: number; message: string; tone: Tone }
const ToastContext = createContext<(message: string, tone?: Tone) => void>(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({children}: {children: ReactNode}) {
  const [items, setItems] = useState<Toast[]>([]);
  const dismiss = useCallback((id: number) => setItems(list => list.filter(t => t.id !== id)), []);
  const push = useCallback((message: string, tone: Tone = "success") => {
    const id = Date.now() + Math.random();
    setItems(list => [...list.slice(-3), {id, message, tone}]);
    setTimeout(() => dismiss(id), tone === "danger" ? 8000 : 4500);
  }, [dismiss]);
  const value = useMemo(() => push, [push]);
  return <ToastContext.Provider value={value}>
    {children}
    <div className="toasts" role="status" aria-live="polite">
      {items.map(t => <div key={t.id} className={`toast tone-${t.tone}`}>
        <span>{t.message}</span>
        <button type="button" aria-label="Dismiss notification" onClick={() => dismiss(t.id)}><X size={14}/></button>
      </div>)}
    </div>
  </ToastContext.Provider>;
}
