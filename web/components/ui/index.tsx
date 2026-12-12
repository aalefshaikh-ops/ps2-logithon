"use client";

import { AlertCircle, Inbox, X } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import type { DocType, PriorityLevel } from "@/lib/types";

export function Button({ className = "", variant = "secondary", type = "button", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {variant?: "primary" | "secondary" | "quiet"}) {
  return <button {...props} type={type} className={`button button-${variant} ${className}`} />;
}
export function Badge({children, tone = "neutral"}: {children: ReactNode; tone?: string}) {
  return <span className={`chip tone-${tone}`}>{children}</span>;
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
export function Card({children, className = ""}: {children: ReactNode; className?: string}) {
  return <section className={`card ${className}`}>{children}</section>;
}
export function Table({children, label, wide = ""}: {children: ReactNode; label: string; wide?: string}) {
  return <div className="table-scroll" tabIndex={0} role="region" aria-label={label}><table className={wide}>{children}</table></div>;
}
export function Tabs<T extends string>({items, value, onChange}: {items: readonly T[]; value: T; onChange: (value:T) => void}) {
  const ref = useRef<HTMLDivElement>(null);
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
      }}>{item}</button>
  ))}</div></div>;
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
const rupees = new Intl.NumberFormat("en-IN", {style:"currency", currency:"INR", minimumFractionDigits:2, maximumFractionDigits:2});
export function Money({value, illustrative = false}: {value: number | null; illustrative?:boolean}) {
  return <span className="num money">{value == null ? "—" : rupees.format(value)}{illustrative && value != null && <small>Estimate</small>}</span>;
}
export function Drawer({open, onClose, title, children, wide = false}: {open:boolean; onClose:() => void; title:string; children:ReactNode; wide?:boolean}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (open && !dialog?.open) dialog?.showModal();
    else if (!open && dialog?.open) dialog.close();
  }, [open]);
  return <dialog ref={ref} aria-labelledby={titleId} className={`drawer ${wide ? "drawer-wide" : ""}`} onCancel={onClose}>
    <header><h2 id={titleId}>{title}</h2><Button aria-label="Close drawer" variant="quiet" onClick={onClose}><X size={18}/></Button></header>
    <div className="drawer-body">{children}</div>
  </dialog>;
}
