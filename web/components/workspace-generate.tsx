"use client";
import {useCallback, useRef, useState, useEffect} from "react";
import dynamic from "next/dynamic";
import {Download} from "lucide-react";
import {ApiError, api, type Document, type Readiness} from "@/lib/api";
import {dateLabel, fieldLabel, filename} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {useToast} from "@/components/toast";
import {AnimatePresence, motion, useReducedMotion} from "motion/react";
import {Badge, Button, Card, DocTypeChip, EmptyState, ErrorState, Skeleton, Table} from "@/components/ui";

const PdfSource = dynamic(() => import("./pdf-source"), {ssr: false, loading: () => <Skeleton label="Loading PDF viewer"/>});
type GenType = "CI" | "PL" | "SB";
const titles: Record<GenType, string> = {CI: "Commercial invoice", PL: "Packing list", SB: "Shipping bill (draft)"};
const order: GenType[] = ["CI", "PL", "SB"];

function Confirm({open, onClose, onConfirm, title, children}: {open: boolean; onClose: () => void; onConfirm: () => void; title: string; children: React.ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLElement | null>(null);
  const reduced = useReducedMotion();
  useEffect(() => {
    const d = ref.current;
    if (open && d && !d.open) {
      triggerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      d.showModal();
    }
  }, [open]);
  const finishClose = () => {
    const d = ref.current;
    if (d?.open) d.close();
    triggerRef.current?.focus();
    triggerRef.current = null;
  };
  return <dialog ref={ref} className="confirm-dialog" aria-labelledby="confirm-title"
    onCancel={e => { e.preventDefault(); onClose(); }}
    onClick={e => { if (e.target === ref.current) onClose(); }}>
    <AnimatePresence onExitComplete={finishClose}>
      {open && <motion.div className="confirm"
        initial={reduced ? { opacity: 1 } : { y: 16, opacity: 0 }}
        animate={{ y: 0, opacity: 1, transition: reduced ? { duration: 0 } : { duration: 0.25, ease: [0.22, 1, 0.36, 1] } }}
        exit={{ opacity: 0, transition: reduced ? { duration: 0 } : { duration: 0.15, ease: "easeIn" } }}>
        <h2 id="confirm-title">{title}</h2><div className="stack">{children}</div>
        <div className="actions confirm-actions"><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={onConfirm}>Generate watermarked draft</Button></div>
      </motion.div>}
    </AnimatePresence>
  </dialog>;
}

function Preview({doc}: {doc: Document}) {
  const pages = useData(useCallback(() => api.getDocumentPages(doc.id), [doc.id]));
  return <div className="stack">
    <div className="actions"><strong>{titles[doc.doc_type as GenType] ?? doc.doc_type} v{doc.version}</strong>
      <a className="button button-secondary" href={api.documentFileUrl(doc.id)} download={filename(doc.file_path)}><Download size={14} aria-hidden/> Download PDF</a></div>
    <PdfSource url={api.documentFileUrl(doc.id)} pages={pages.data ?? []} box={null}/>
  </div>;
}

function TypeCard({id, type, r, versions, goIssues, openFields, onGenerated}: {id: number; type: GenType; r: Readiness; versions: Document[];
  goIssues: () => void; openFields: (documentId: number) => void; onGenerated: (d: Document) => void}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [problem, setProblem] = useState<{missing: string[]; blocked: string[]} | null>(null);
  const [error, setError] = useState("");
  const [shown, setShown] = useState<Document | null>(null);
  async function run(force: boolean) {
    setBusy(true); setError(""); setProblem(null); setConfirm(false);
    try {
      const doc = await api.generateDocument(id, type, force);
      setShown(doc); onGenerated(doc);
      toast(`${titles[type]} generated${force ? " as a watermarked draft" : ""}.`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        const d = (e.detail ?? {}) as {missing?: string[]; blocked?: string[]};
        setProblem({missing: d.missing ?? [], blocked: d.blocked ?? []});
      } else { setError(e instanceof Error ? e.message : "Generation failed."); toast("Generation failed.", "danger"); }
    } finally { setBusy(false); }
  }
  const stop = [...r.missing, ...r.blocked];
  const current = shown ?? versions[0] ?? null;
  return <Card tilt>
    <div className="card-head"><div className="actions"><h2>{titles[type]}</h2><Badge tone={r.ready ? "success" : "warning"}>{r.ready ? "Ready" : "Not ready"}</Badge></div>
      <div className="actions">
        <Button variant="primary" disabled={!r.ready || busy} onClick={() => run(false)}>{busy ? "Generating…" : "Generate"}</Button>
        {!r.ready && <Button disabled={busy} onClick={() => setConfirm(true)}>Generate anyway (watermarked draft)</Button>}
      </div></div>
    <div className="card-body stack">
      {stop.length > 0 && <p className="withheld">Blocked by: {stop.map(k => fieldLabel(k)).join(", ")}. {r.missing.length ? "Missing fields have no value on the verified record. " : ""}Resolve them in Issues or confirm them in Fields.</p>}
      {problem && <div role="alert" className="withheld"><strong>The server refused to generate this document.</strong>
        {problem.missing.length > 0 && <p>Missing: {problem.missing.map(fieldLabel).join(", ")}</p>}
        {problem.blocked.length > 0 && <p>Blocked: {problem.blocked.map(fieldLabel).join(", ")}</p>}</div>}
      {error && <p className="error-text" role="alert">{error}</p>}
      <details><summary>Required fields ({r.fields.length})</summary>
        <Table label={`${titles[type]} required fields`} wide="tight-table"><thead><tr>{["Field", "Value", "Status", "Source"].map(h => <th scope="col" key={h}>{h}</th>)}</tr></thead>
          <tbody>{r.fields.map(f => <tr key={f.field_key}>
            <th scope="row">{fieldLabel(f.field_key)}</th><td className="num">{f.value ?? <span className="subtle">Missing</span>}</td>
            <td><Badge tone={f.status === "unverified" ? "warning" : "success"}>{f.status}</Badge>
              {f.issue_ids.length > 0 && <button type="button" className="inline-link block" onClick={goIssues}>Issue {f.issue_ids.map(i => `#${i}`).join(", ")}</button>}</td>
            <td>{f.source_document ? <button type="button" className="inline-link" onClick={() => openFields(f.source_document!.document_id)}>
              <DocTypeChip type={f.source_document.doc_type}/> {f.source_document.filename}</button> : <span className="subtle">—</span>}</td>
          </tr>)}</tbody></Table></details>
      {versions.length > 0 && <div><h3 className="trace-title">Generated versions</h3>
        <ul className="version-list">{versions.map(v => <li key={v.id}><button type="button" className="inline-link" onClick={() => setShown(v)}>v{v.version}</button>
          <span className="subtle num"> · {dateLabel(v.created_at)}</span></li>)}</ul></div>}
      {current && <Preview doc={current}/>}
    </div>
    <Confirm open={confirm} onClose={() => setConfirm(false)} onConfirm={() => run(true)} title="Generate a draft with unverified fields?">
      <p>This document will be stamped as a draft and may contain values that are still unverified: {stop.map(fieldLabel).join(", ") || "none listed"}.</p>
      <p className="subtle">It is saved to the shipment and recorded in the timeline.</p>
    </Confirm>
  </Card>;
}

export function Generate({id, goIssues, openFields}: {id: number; goIssues: () => void; openFields: (documentId: number) => void}) {
  const load = useCallback(() => Promise.all([api.getReadiness(id), api.listDocuments(id)]), [id]);
  const state = useData(load);
  const [fresh, setFresh] = useState<Document[]>([]);
  if (state.loading) return <Card><Skeleton label="Loading readiness"/></Card>;
  if (state.error || !state.data) return <Card><ErrorState message={state.error ?? "No data."} retry={state.reload}/></Card>;
  const [readiness, docs] = state.data;
  const all = [...fresh, ...docs].filter((d, i, a) => a.findIndex(x => x.id === d.id) === i);
  if (!order.some(t => readiness[t])) return <Card><EmptyState title="Nothing to generate" message="Readiness is not available for this shipment."/></Card>;
  return <div className="stack">{order.filter(t => readiness[t]).map(t =>
    <TypeCard key={t} id={id} type={t} r={readiness[t]} goIssues={goIssues} openFields={openFields}
      versions={all.filter(d => d.channel === "generated" && d.doc_type === t).sort((a, b) => b.version - a.version)}
      onGenerated={d => setFresh(f => [d, ...f])}/>)}</div>;
}
