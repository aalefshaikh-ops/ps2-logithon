"use client";
import {useCallback, useRef, useState} from "react";
import Link from "next/link";
import { ArrowLeft, CalendarClock, FileText, Upload } from "lucide-react";
import {api, USE_MOCKS, type Issue} from "@/lib/api";
import {fieldLabel, deadlineLabel, filename} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Button, Card, ConfidenceBar, docName, DocTypeChip, EmptyState, ErrorState, Money, PriorityChip, Skeleton, Table, Tabs} from "@/components/ui";

const tabs = ["Documents","Fields","Compare","Issues","Incentives","Generate","Timeline"] as const;
const regulated = new Set(["fob_value","total_value","unit_price","quantity","currency","hs_code"]);

function Documents({id}: {id:number}) {
  const load = useCallback(() => api.listDocuments(id), [id]);
  const state = useData(load);
  const ref = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  async function upload(files: FileList | null) {
    if (!files?.length || busy) return;
    setBusy(true); setError(""); setFeedback("");
    try {
      for (const file of Array.from(files)) {
        if (!/\.(pdf|png|jpe?g|xlsx|csv|eml)$/i.test(file.name)) throw new Error(`Unsupported file type for ${file.name}.`);
        await api.uploadDocument(id, file);
      }
      setFeedback(USE_MOCKS ? "Added to this mock shipment." : "Upload complete. Check the document status below.");
    } catch (error) { setError(error instanceof Error ? error.message : "Upload failed."); }
    finally { state.reload(); setBusy(false); if (ref.current) ref.current.value = ""; }
  }
  return <div className="stack">
    <div className="dropzone" data-drag={dragging} onDragOver={e => {e.preventDefault(); setDragging(true);}}
      onDragLeave={() => setDragging(false)} onDrop={e => {e.preventDefault(); setDragging(false); void upload(e.dataTransfer.files);}}>
      <Upload size={25} aria-hidden/><div><h2>Upload documents</h2><p className="subtle">Drop PDF, scan, Excel, CSV or email files here.</p></div>
      <div className="actions"><Button onClick={() => ref.current?.click()} disabled={busy}>{busy ? "Uploading…" : "Choose files"}</Button></div>
      <input ref={ref} aria-label="Upload document files" type="file" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.xlsx,.csv,.eml" onChange={e => void upload(e.target.files)}/>
    </div>
    {feedback && <p role="status" className="subtle">{feedback}</p>}{error && <p role="alert" className="error-text">{error}</p>}
    <Card>
      <div className="card-head"><h2>Shipment documents</h2><Button variant="quiet" onClick={state.reload}>Refresh</Button></div>
      {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
        : !state.data?.length ? <EmptyState title="No documents uploaded" message="Add documents to populate the comparison."/>
        : <Table label="Shipment document list" wide="tight-table"><thead><tr>{["Document","Type","Format","Channel","Version","Status"].map(h => <th scope="col" key={h}>{h}</th>)}</tr></thead>
          <tbody>{state.data.map(d => <tr key={d.id}><td><div className="flex items-start gap-2"><FileText size={15} className="shrink-0 mt-0.5" aria-hidden/>{filename(d.file_path)}</div></td><td><DocTypeChip type={d.doc_type}/></td>
            <td>{d.source_format.toUpperCase()}</td><td>{d.channel}</td><td className="num">v{d.version}</td>
            <td><Badge tone={d.status === "extracted" ? "success" : d.status === "failed" ? "danger" : "neutral"}>{d.status}</Badge>
              {(d.error || d.progress) && <div className="subtle mt-1 text-xs">{d.error ?? d.progress}</div>}</td></tr>)}</tbody></Table>}
    </Card>
  </div>;
}

function Compare({id}: {id:number}) {
  const load = useCallback(() => api.compare(id), [id]);
  const state = useData(load);
  return <Card><div className="card-head"><h2>Field comparison</h2><div className="actions"><Badge tone="danger">Mismatch</Badge><Badge>Missing</Badge></div></div>
    {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
    : !state.data?.rows.length ? <EmptyState title="No comparison available" message="Add and extract shipment documents first."/>
    : <Table label="Cross-document field matrix" wide="matrix"><thead><tr><th scope="col">Field</th>
      {state.data.columns.map(c => <th scope="col" key={c.document_id}><DocTypeChip type={c.doc_type}/></th>)}</tr></thead>
      <tbody>{state.data.rows.map(row => {
        const counts = new Map<string, number>();
        for (const c of Object.values(row.cells)) if (c) counts.set(c.value, (counts.get(c.value) ?? 0) + 1);
        const ranked = [...counts.entries()].sort((a,b) => b[1]-a[1]);
        const majority = ranked[0] && ranked[0][1] > (ranked[1]?.[1] ?? 0) ? ranked[0][0] : undefined;
        return <tr key={row.field_key}><td><strong>{row.label}</strong>{row.note && <p className="subtle text-xs">{row.note}</p>}</td>
          {state.data!.columns.map(c => {
            const cell = row.cells[c.doc_type];
            const wrong = cell && row.status === "mismatch" && cell.value !== majority;
            return <td key={c.document_id} className={cell ? wrong ? "mismatch" : "" : "missing"}>
              {cell ? <>{wrong && <span className="sr-only">Mismatch. </span>}<span className="num">{cell.value}</span>
                {cell.needs_confirmation && <ConfidenceBar value={cell.confidence}/>}</> : <span aria-label="Missing">—</span>}</td>;
          })}</tr>;
      })}</tbody></Table>}
  </Card>;
}

function Issues({id}: {id:number}) {
  const load = useCallback(() => api.listIssues(id), [id]);
  const state = useData(load);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function act(issue: Issue, action: "suggest" | "accept") {
    setFeedback(""); setError("");
    if (USE_MOCKS) { setFeedback("Preview only. No issue or approval was changed."); return; }
    setBusy(true);
    try {
      if (action === "suggest") { await api.suggestIssue(issue.id); setFeedback("Suggestion added."); }
      else { await api.acceptIssue(issue.id, "Export desk"); setFeedback("Issue updated."); }
      state.reload();
    } catch (error) { setError(error instanceof Error ? error.message : "The issue could not be updated."); }
    finally { setBusy(false); }
  }
  if (state.loading) return <Card><Skeleton/></Card>;
  if (state.error) return <Card><ErrorState message={state.error} retry={state.reload}/></Card>;
  if (!state.data?.length) return <Card><EmptyState title="No issues found"/></Card>;
  return <div className="stack">{feedback && <p role="status">{feedback}</p>}{error && <p role="alert" className="error-text">{error}</p>}
    {state.data.map(issue => <Card key={issue.id}>
      <div className="card-head"><div className="actions"><h2>{issue.field_key ? fieldLabel(issue.field_key) : issue.required_doc_type ? docName(issue.required_doc_type) : "Document"}</h2>
        <Badge tone={issue.severity}>{issue.severity}</Badge><Badge>{issue.kind.replaceAll("_"," ")}</Badge><Badge>{issue.status.replaceAll("_"," ")}</Badge></div>
        {issue.inr_impact !== null && <Money value={issue.inr_impact} illustrative/>}</div>
      <div className="card-body"><ul className="findings">{issue.values_json.map(v => <li key={v.document_id}>
        <DocTypeChip type={v.doc_type}/><div><span className="num">{v.value ?? "Missing"}</span>
          {v.source_snippet && <small className="subtle">{v.source_snippet}</small>}</div>
      </li>)}</ul>
      {issue.note && <p className="subtle">{issue.note}</p>}
      {issue.suggestion_reason && <p><strong>Suggested {issue.suggested_value ?? "action"}</strong> · {issue.suggestion_reason}</p>}
      <div className="actions"><Button disabled={busy} onClick={() => void act(issue, "suggest")}>Suggest fix</Button>
        <Button disabled={busy || (!USE_MOCKS && issue.status !== "fix_suggested")} onClick={() => void act(issue, "accept")}>
          {issue.field_key && regulated.has(issue.field_key) ? "Send for approval" : "Accept"}</Button></div>
      </div>
    </Card>)}
  </div>;
}

export function Workspace({id}: {id:number}) {
  const load = useCallback(() => api.getShipment(id), [id]);
  const state = useData(load);
  const [tab, setTab] = useState<typeof tabs[number]>("Documents");
  const s = state.data;
  return <>
    <Link href="/shipments" className="inline-link breadcrumb"><ArrowLeft size={14} className="inline mr-1" aria-hidden/> Shipments</Link>
    {state.loading ? <Card><Skeleton label="Loading shipment"/></Card> : state.error ? <Card><ErrorState message={state.error} retry={state.reload}/></Card> : s && <>
      <header className="page-head"><div><div className="actions"><h1>{s.ref}</h1><PriorityChip level={s.priority_level}/></div>
        <div className="attributes"><span>{s.client_name ?? `Client ${s.client_id}`}</span><span>{s.cargo_type}</span>
          {(s.dest_port || s.dest_country) && <span>{[s.dest_port,s.dest_country].filter(Boolean).join(", ")}</span>}
          <span className="num"><CalendarClock size={15} aria-hidden/> {s.filing_deadline ? `${deadlineLabel(s.filing_deadline)} IST` : "No filing deadline"}</span></div>
      </div></header>
      <Tabs items={tabs} value={tab} onChange={setTab}/>
      <div id="workspace-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "Documents" ? <Documents id={id}/> : tab === "Compare" ? <Compare id={id}/> : tab === "Issues" ? <Issues id={id}/>
          : <Card><EmptyState title={`${tab} preview`} message={{ Fields:"Source viewer and field confirmations are part of the next delivery.", Incentives:"The incentive trace and simulator will appear here.", Generate:"Document readiness and generation will appear here.", Timeline:"Shipment audit history will appear here." }[tab]}/></Card>}
      </div>
    </>}
  </>;
}
