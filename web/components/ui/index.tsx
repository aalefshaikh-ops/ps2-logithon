"use client";

import { AlertCircle, Inbox, X } from "lucide-react";
import { AnimatePresence, LayoutGroup, animate, motion, useMotionValue, useReducedMotion, useSpring } from "motion/react";
import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore, type ButtonHTMLAttributes, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import type { DocType, PriorityLevel } from "@/lib/types";

export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback((onStoreChange: () => void) => {
    if (typeof window === "undefined") return () => {};
    const mql = window.matchMedia(query);
    mql.addEventListener("change", onStoreChange);
    return () => mql.removeEventListener("change", onStoreChange);
  }, [query]);
  const getSnapshot = useCallback(
    () => (typeof window === "undefined" ? false : window.matchMedia(query).matches),
    [query]
  );
  return useSyncExternalStore(subscribe, getSnapshot, () => false);
}

export function useMotionDisabled(): boolean {
  const reducedFromMotion = useReducedMotion();
  const reducedFromQuery = useMediaQuery("(prefers-reduced-motion: reduce)");
  return Boolean(reducedFromMotion || reducedFromQuery);
}

export function Button({ className = "", variant = "secondary", type = "button", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {variant?: "primary" | "secondary" | "quiet"}) {
  return <button {...props} type={type} className={`button button-${variant} ${className}`} />;
}
export function Badge({children, tone = "neutral", pulse = false}: {children: ReactNode; tone?: string; pulse?: boolean}) {
  return <span className={`chip tone-${tone}${pulse ? " chip-pulse" : ""}`}>{children}</span>;
}
export function PriorityChip({level}: {level?: PriorityLevel | null}) {
  return <Badge tone={level?.toLowerCase()}>{level ? <><span className="chip-dot" />{level}</> : "Unranked"}</Badge>;
}
const docLabels: Record<DocType,string> = { PO:"Purchase order", CI:"Commercial invoice", PL:"Packing list", SI:"Shipping instructions", SB:"Shipping bill",
  DRUG_EXPORT_LICENCE:"Drug export licence", HEALTH_CERT:"Health certificate", MSDS:"MSDS", OTHER:"Other" };
export function docName(type: DocType) { return docLabels[type]; }
export function DocTypeChip({type}: {type: DocType}) {
  return <span title={docName(type)} className="chip tone-neutral doc-chip">{type.length > 5 ? docName(type) : type}</span>;
}
export function ConfidenceBar({value}: {value: number}) {
  const percent = Math.round(Math.max(0, Math.min(1, value)) * 100);
  return <div className={`confidence ${percent < 75 ? "confidence-low" : ""}`}><progress aria-label="Extraction confidence" max={100} value={percent}/><span className="num">{percent}%</span></div>;
}
export function Card({children, className = "", tilt = false, staggerIndex = 0}: {children: ReactNode; className?: string; tilt?: boolean; staggerIndex?: number}) {
  const canHover = useMediaQuery("(hover: hover) and (pointer: fine)");
  const motionDisabled = useMotionDisabled();
  const tiltActive = tilt && canHover && !motionDisabled;
  const rawX = useMotionValue(0);
  const rawY = useMotionValue(0);
  const rotateX = useSpring(rawX, { stiffness: 260, damping: 24, mass: 0.6 });
  const rotateY = useSpring(rawY, { stiffness: 260, damping: 24, mass: 0.6 });
  useEffect(() => {
    if (!tiltActive) { rawX.set(0); rawY.set(0); }
  }, [tiltActive, rawX, rawY]);
  if (motionDisabled) {
    return <section className={`card ${className}`}>{children}</section>;
  }
  const entrance = {
    initial: { opacity: 0, y: 12 },
    animate: { opacity: 1, y: 0 },
    transition: { duration: 0.28, ease: "easeOut" as const, delay: Math.min(staggerIndex, 6) * 0.05 },
  };
  if (!tiltActive) {
    return <motion.section className={`card ${className}`} {...entrance}>{children}</motion.section>;
  }
  const onPointerMove = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.pointerType === "touch") return;
    const rect = event.currentTarget.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const nx = ((event.clientX - rect.left) / rect.width - 0.5) * 2;
    const ny = ((event.clientY - rect.top) / rect.height - 0.5) * 2;
    rawX.set(Math.max(-4, Math.min(4, -ny * 4)));
    rawY.set(Math.max(-4, Math.min(4, nx * 4)));
  };
  const reset = () => { rawX.set(0); rawY.set(0); };
  return <motion.section className={`card ${className}`}
    {...entrance}
    style={{ transformPerspective: 1200, rotateX, rotateY }}
    onPointerMove={onPointerMove}
    onPointerLeave={reset}
    onPointerCancel={reset}>{children}</motion.section>;
}
export function Table({children, label, wide = ""}: {children: ReactNode; label: string; wide?: string}) {
  return <div className="table-scroll" tabIndex={0} role="region" aria-label={label}><table className={wide}>{children}</table></div>;
}
export function Tabs<T extends string>({items, value, onChange}: {items: readonly T[]; value: T; onChange: (value:T) => void}) {
  const ref = useRef<HTMLDivElement>(null);
  const tablistId = useId();
  const reduced = useMotionDisabled();
  const [edge, setEdge] = useState({left: false, right: false});
  const measure = useCallback(() => {
    const el = ref.current;
    if (el) setEdge({left: el.scrollLeft > 4, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 4});
  }, []);
  useEffect(() => { // bring the active tab into view and show which sides still overflow
    const el = ref.current;
    const tab = el?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (el && tab) el.scrollTo({left: Math.max(0, tab.offsetLeft - (el.clientWidth - tab.offsetWidth) / 2)});
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [value, measure]);
  return <div className="tabs-wrap" data-left={edge.left} data-right={edge.right}>
  <LayoutGroup id={tablistId}>
  <div ref={ref} onScroll={measure} className="tabs" role="tablist" aria-label="Shipment workspace">{items.map((item, index) => (
    <button key={item} id={`tab-${item}`} aria-controls="workspace-panel" role="tab" aria-selected={item === value}
      tabIndex={item === value ? 0 : -1} onClick={() => onChange(item)} onKeyDown={event => {
        const active = event.key === "ArrowRight" ? (index + 1) % items.length
          : event.key === "ArrowLeft" ? (index + items.length - 1) % items.length
          : event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : null;
        if (active === null) return;
        event.preventDefault();
        onChange(items[active]);
        document.getElementById(`tab-${items[active]}`)?.focus();
      }}>
      {item === value && <motion.span layoutId={reduced ? undefined : "active-tab-pill"} className="tab-pill" aria-hidden="true"
        transition={reduced ? { duration: 0 } : { duration: 0.2, ease: "easeOut" }} />}
      <span className="tab-label">{item}</span>
    </button>
  ))}</div>
  </LayoutGroup></div>;
}
export function EmptyState({title, message}: {title:string; message?:string}) {
  return <div className="state"><Inbox size={22} aria-hidden/><strong>{title}</strong>{message && <p>{message}</p>}</div>;
}
export function ErrorState({message, retry}: {message:string; retry?:() => void}) {
  return <div className="state" role="alert"><AlertCircle size={22} aria-hidden/><strong>Could not load this view</strong><p>{message}</p>
    {retry && <Button onClick={retry}>Try again</Button>}</div>;
}
export function Skeleton({label = "Loading"}: {label?:string}) {
  return <div role="status" aria-label={label} className="skeleton">{[0,1,2].map(i => <div key={i}/>)}</div>;
}
const defaultNumberFormat = (n: number) => String(Math.round(n));
export function TweenNumber({ value, format = defaultNumberFormat, fromZeroOnMount = false, duration = 0.3 }: {
  value: number; format?: (n: number) => string; fromZeroOnMount?: boolean; duration?: number;
}) {
  const reduced = useMotionDisabled();
  const spanRef = useRef<HTMLSpanElement>(null);
  const prevRef = useRef<number | null>(fromZeroOnMount ? null : value);
  const formatRef = useRef(format);
  useEffect(() => { formatRef.current = format; });
  useEffect(() => {
    const el = spanRef.current;
    const isInitial = prevRef.current === null;
    const from = prevRef.current ?? 0;
    prevRef.current = value;
    if (!el) return;
    if ((from === value && !isInitial) || reduced) {
      el.textContent = formatRef.current(value);
      return;
    }
    const controls = animate(from, value, {
      duration: isInitial && fromZeroOnMount ? duration : 0.3,
      ease: "easeOut",
      onUpdate: latest => { el.textContent = formatRef.current(latest); },
      onComplete: () => { el.textContent = formatRef.current(value); },
    });
    return () => controls.stop();
  }, [value, reduced, fromZeroOnMount, duration]);
  return <span ref={spanRef}>{format(value)}</span>;
}
const rupees = new Intl.NumberFormat("en-IN", {style:"currency", currency:"INR", minimumFractionDigits:2, maximumFractionDigits:2});
export const formatRupees = (v: number) => rupees.format(v);
export function Money({value, illustrative = false}: {value: number | null; illustrative?:boolean}) {
  return <span className="num money">{value == null ? "—" : <TweenNumber value={value} format={formatRupees}/>}{illustrative && value != null && <small>Estimate</small>}</span>;
}
export function Drawer({open, onClose, title, children, wide = false}: {open:boolean; onClose:() => void; title:string; children:ReactNode; wide?:boolean}) {
  const ref = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLElement | null>(null);
  const reduced = useMotionDisabled();
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (open && dialog && !dialog.open) {
      triggerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      dialog.showModal();
    }
  }, [open]);
  const finishClose = () => {
    const dialog = ref.current;
    if (dialog?.open) dialog.close();
    triggerRef.current?.focus();
    triggerRef.current = null;
  };
  return <dialog ref={ref} aria-labelledby={titleId} className={`drawer ${wide ? "drawer-wide" : ""}`}
    onCancel={event => { event.preventDefault(); onClose(); }}
    onClick={event => { if (event.target === ref.current) onClose(); }}>
    <AnimatePresence onExitComplete={finishClose}>
      {open && <motion.div className="drawer-panel"
        initial={reduced ? false : { x: "100%", opacity: 0 }}
        animate={{ x: 0, opacity: 1, transition: reduced ? { duration: 0 } : { duration: 0.25, ease: [0.22, 1, 0.36, 1] } }}
        exit={{ opacity: 0, transition: reduced ? { duration: 0 } : { duration: 0.15, ease: "easeIn" } }}>
        <header><h2 id={titleId}>{title}</h2><Button aria-label="Close drawer" variant="quiet" onClick={onClose}><X size={18}/></Button></header>
        <div className="drawer-body">{children}</div>
      </motion.div>}
    </AnimatePresence>
  </dialog>;
}
