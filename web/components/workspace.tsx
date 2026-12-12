"use client";
import {useCallback, useState} from "react";
import Link from "next/link";
import { ArrowLeft, CalendarClock } from "lucide-react";
import {api, USE_MOCKS, type Issue} from "@/lib/api";
import {fieldLabel, deadlineLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Button, Card, ConfidenceBar, docName, DocTypeChip, EmptyState, ErrorState, Money, PriorityChip, Skeleton, Table, Tabs} from "@/components/ui";

import {Fields, type FieldTarget} from "./workspace-fields";
import {Documents} from "./workspace-documents";

const tabs = ["Documents","Fields","Compare","Issues","Incentives","Generate","Timeline"] as const;
const regulated = new Set(["fob_value","total_value","unit_price","quantity","currency","hs_code"]);

function Compare({id, openFields}: {id:number; openFields:(documentId:number, fieldId:number) => void}) {
  const load = useCallback(() => Promise.all([api.compare(id), api.listIssues(id)]), [id]);
  const state = useData(load);
  const [matrix, issues] = state.data ?? [];
  const findings = new Map(issues?.map(issue => [issue.id, issue]));
  const tones = {match:"success", mismatch:"danger", missing:"neutral", single:"info"};
  return <Card className="compare-card"><div className="card-head"><h2>Field comparison</h2></div>
    {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
    : !matrix?.rows.length ? <EmptyState title="No comparison available" message="Add and extract shipment documents first."/>
    : <Table label="Cross-document field matrix" wide="matrix"><thead><tr><th scope="col">Field</th>
      {matrix.columns.map(c => <th scope="col" key={c.document_id}><DocTypeChip type={c.doc_type}/></th>)}</tr></thead>
      <tbody>{matrix.rows.map(row => {
        const majority = row.issue_id === undefined ? null : findings.get(row.issue_id)?.majority_value;
        return <tr key={row.field_key}><th scope="row"><strong>{row.label}</strong>
          <div className="mt-1"><Badge tone={tones[row.status]}>{row.status}</Badge></div>
          {row.note && <p className="subtle text-xs">{row.note}</p>}</th>
          {matrix.columns.map(c => {
            const cell = row.cells[c.doc_type];
            const wrong = cell && row.status === "mismatch" && cell.value !== majority;
            return <td key={c.document_id} className={cell ? wrong ? "mismatch" : "" : "missing"}>
              {cell ? <><button type="button" className="compare-cell num"
                aria-label={`View ${row.label} on ${c.doc_type}: ${cell.value}`}
                onClick={() => openFields(c.document_id, cell.extracted_field_id)}>{cell.value}</button>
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
  const [target, setTarget] = useState<FieldTarget | null>(null);
  const s = state.data;
  function openFields(documentId:number, fieldId?:number) {
    setTarget({documentId, fieldId});
    setTab("Fields");
  }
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
        {tab === "Documents" ? <Documents id={id} onOpen={openFields}/> : tab === "Fields" ? <Fields id={id} target={target} select={setTarget}/> : tab === "Compare" ? <Compare id={id} openFields={openFields}/> : tab === "Issues" ? <Issues id={id}/>
          : <Card><EmptyState title={`${tab} preview`} message={{ Incentives:"The incentive trace and simulator will appear here.", Generate:"Document readiness and generation will appear here.", Timeline:"Shipment audit history will appear here." }[tab]}/></Card>}
      </div>
    </>}
  </>;
}
