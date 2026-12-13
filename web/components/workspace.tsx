"use client";
import {useCallback, useState} from "react";
import Link from "next/link";
import { ArrowLeft, CalendarClock } from "lucide-react";
import {motion} from "motion/react";
import {api, API_BASE} from "@/lib/api";
import {deadlineLabel, fieldLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Card, ConfidenceBar, DocTypeChip, EmptyState, ErrorState, PriorityChip, Skeleton, Table, Tabs, useMotionDisabled} from "@/components/ui";

import {Fields, type FieldTarget} from "./workspace-fields";
import {Issues} from "./workspace-issues";
import {Documents} from "./workspace-documents";
import {Incentives} from "./workspace-incentives";
import {Generate} from "./workspace-generate";
import {Timeline} from "./workspace-timeline";
import {BuyerHistory} from "./buyer-history";

const tabs = ["Documents","Fields","Compare","Issues","Incentives","Generate","Timeline"] as const;


function Compare({id, openFields}: {id:number; openFields:(documentId:number, fieldId:number) => void}) {
  const load = useCallback(() => Promise.all([api.compare(id), api.listIssues(id)]), [id]);
  const state = useData(load);
  const [matrix, issues] = state.data ?? [];
  const findings = new Map(issues?.map(issue => [issue.id, issue]));
  const tones = {match:"success", mismatch:"danger", missing:"neutral", single:"info"};
  return <Card tilt className="compare-card"><div className="card-head"><h2>Field comparison</h2></div>
    {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
    : !matrix?.rows.length ? <EmptyState title="No comparison available" message="Add and extract shipment documents first."/>
    : <Table label="Cross-document field matrix" wide="matrix"><thead><tr><th scope="col">Field</th>
      {matrix.columns.map(c => <th scope="col" key={c.document_id}><DocTypeChip type={c.doc_type}/></th>)}</tr></thead>
      <tbody>{matrix.rows.map(row => {
        const majority = row.issue_id === undefined ? null : findings.get(row.issue_id)?.majority_value;
        return <tr key={row.field_key}><th scope="row"><strong>{fieldLabel(row.field_key)}</strong>
          <div className="mt-1"><Badge tone={tones[row.status]}>{row.status}</Badge></div>
          {row.note && <p className="subtle text-xs">{row.note}</p>}</th>
          {matrix.columns.map(c => {
            const cell = row.cells[c.doc_type];
            const wrong = cell && row.status === "mismatch" && cell.value !== majority;
            return <td key={c.document_id} className={cell ? wrong ? "mismatch" : "" : "missing"}>
              {cell ? <><button type="button" className="compare-cell num"
                aria-label={`View ${fieldLabel(row.field_key)} on ${c.doc_type}: ${cell.value}`}
                onClick={() => openFields(c.document_id, cell.extracted_field_id)}>{cell.value}</button>
                {cell.needs_confirmation && <ConfidenceBar value={cell.confidence}/>}</> : <span aria-label="Missing">—</span>}</td>;
          })}</tr>;
      })}</tbody></Table>}
  </Card>;
}

export function Workspace({id, sourceDocumentId}: {id:number; sourceDocumentId?:number}) {
  const load = useCallback(() => api.getShipment(id), [id]);
  const state = useData(load);
  const [tab, setTab] = useState<typeof tabs[number]>(sourceDocumentId ? "Fields" : "Documents");
  const [target, setTarget] = useState<FieldTarget | null>(sourceDocumentId ? {documentId:sourceDocumentId} : null);
  const reduced = useMotionDisabled();
  const s = state.data;
  function openFields(documentId:number, fieldId?:number) {
    setTarget({documentId, fieldId});
    setTab("Fields");
  }
  return <>
    <Link href="/shipments" className="inline-link breadcrumb"><ArrowLeft size={14} className="inline mr-1" aria-hidden/> Shipments</Link>
    {state.loading ? <Card><Skeleton label="Loading shipment"/></Card> : state.error ? <Card><ErrorState message={state.error} retry={state.reload}/></Card> : s && <>
      <header className="page-head"><div><div className="actions">
        <motion.h1 layoutId={reduced ? undefined : `shipment-ref-${id}`}
          style={{ display: "inline-block" }}
          transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}>{s.ref}</motion.h1>
        <PriorityChip level={s.priority_level}/></div>
        <div className="attributes"><span>{s.client_name ?? `Client ${s.client_id}`}</span><span>{s.cargo_type}</span>
          {(s.dest_port || s.dest_country) && <span>{[s.dest_port,s.dest_country].filter(Boolean).join(", ")}</span>}
          <span className="num"><CalendarClock size={15} aria-hidden/> {s.filing_deadline ? `${deadlineLabel(s.filing_deadline)} IST` : "No filing deadline"}</span></div>
      </div><div className="actions"><BuyerHistory id={id}/>
        <a className="button button-secondary" href={`${API_BASE}/shipments/${id}/report.txt`} download>Download report</a></div></header>
      <Tabs items={tabs} value={tab} onChange={setTab}/>
      <div id="workspace-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "Documents" ? <Documents id={id} onOpen={openFields}/> : tab === "Fields" ? <Fields id={id} target={target} select={setTarget}/> : tab === "Compare" ? <Compare id={id} openFields={openFields}/> : tab === "Issues" ? <Issues id={id}/> : tab === "Incentives" ? <Incentives id={id} goIssues={() => setTab("Issues")}/> : tab === "Generate" ? <Generate id={id} goIssues={() => setTab("Issues")} openFields={documentId => openFields(documentId)}/>
          : <Timeline id={id}/>}
      </div>
    </>}
  </>;
}
