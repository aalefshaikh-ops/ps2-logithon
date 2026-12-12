"use client";
import {useCallback, useEffect, useState} from "react";
import Link from "next/link";
import { ArrowLeft, CalendarClock, CheckCircle2, FileText } from "lucide-react";
import {motion} from "motion/react";
import {api, type Document, type Issue, type ShipmentDetail} from "@/lib/api";
import {deadlineLabel, fieldLabel, filename} from "@/lib/format";
import {cacheShipmentRef, getCachedShipmentRef} from "@/lib/nav-state";
import {useData} from "@/lib/use-data";
import {Badge, Card, ConfidenceBar, DocTypeChip, EmptyState, ErrorState, Skeleton, Table, Tabs, useMediaQuery, useMotionDisabled} from "@/components/ui";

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

type DocVerification = { verified: boolean; verifiedCount: number; totalCount: number };

function DocumentStack({docs, issues, verifiedMap, onOpen}: {
  docs: Document[];
  issues: Issue[];
  verifiedMap: Record<number, DocVerification>;
  onOpen: (documentId: number) => void;
}) {
  const canHover = useMediaQuery("(hover: hover) and (pointer: fine)");
  const motionDisabled = useMotionDisabled();
  const resolvedCount = issues.filter(i => i.status === "resolved").length;
  const depthGap = Math.max(8, 22 - resolvedCount * 4);
  const yGap = Math.max(18, 26 - resolvedCount * 2);
  const stageHeight = docs.length ? 86 + (docs.length - 1) * yGap : 0;

  return <Card tilt>
    <div className="card-head">
      <h2>Document stack</h2>
      <span className="subtle num">{docs.length} {docs.length === 1 ? "document" : "documents"}</span>
    </div>
    <div className="card-body">
      {!docs.length ? <EmptyState title="No documents uploaded" message="Upload documents to populate the shipment stack."/>
      : <div className="doc-stack-stage" style={{ minHeight: `${stageHeight}px` }}>
        <div className="doc-stack">
          {docs.map((doc, i) => {
            const v = verifiedMap[doc.id];
            const isVerified = Boolean(v?.verified);
            const z = -(docs.length - 1 - i) * depthGap + (isVerified ? 18 : 0);
            const y = i * yGap - (isVerified ? 6 : 0);
            const rotateX = -4;
            const clickable = doc.status === "extracted";
            return <motion.button key={doc.id} type="button"
              className={`doc-stack-card ${isVerified ? "doc-stack-card-verified" : ""}`}
              disabled={!clickable}
              onClick={() => { if (clickable) onOpen(doc.id); }}
              style={{ zIndex: i + 1 }}
              initial={false}
              animate={{ z, y, rotateX }}
              whileHover={!motionDisabled && canHover ? { z: z + 24, y: y - 8, rotateX: 0 } : undefined}
              transition={motionDisabled ? { duration: 0 } : { type: "spring", stiffness: 280, damping: 24 }}>
              <span className="doc-stack-card-left">
                <FileText size={14} aria-hidden/>
                <DocTypeChip type={doc.doc_type}/>
                <strong className="doc-stack-name">{filename(doc.file_path)}</strong>
              </span>
              <span className="doc-stack-card-right">
                {isVerified ? <Badge tone="success"><CheckCircle2 size={12} aria-hidden/> Verified</Badge>
                  : v && v.verifiedCount > 0 ? <Badge tone="info"><span className="num">{v.verifiedCount}/{v.totalCount}</span> verified</Badge>
                  : <Badge tone={doc.status === "extracted" ? "neutral" : "warning"}>{doc.status}</Badge>}
              </span>
            </motion.button>;
          })}
        </div>
      </div>}
    </div>
  </Card>;
}

function RouteProgress({shipment, docs, issues, verifiedMap}: {
  shipment: ShipmentDetail;
  docs: Document[];
  issues: Issue[];
  verifiedMap: Record<number, DocVerification>;
}) {
  const motionDisabled = useMotionDisabled();
  const origin = shipment.origin_port ?? "Origin pending";
  const destination = shipment.dest_port ?? shipment.dest_country ?? "Destination pending";
  const hasPorts = Boolean(shipment.origin_port || shipment.dest_port);
  const extractedCount = docs.filter(d => d.status === "extracted").length;
  const verifiedCount = docs.filter(d => Boolean(verifiedMap[d.id]?.verified)).length;
  const resolvedCount = issues.filter(i => i.status === "resolved").length;
  const totalSteps = docs.length * 2 + issues.length;
  const completedSteps = extractedCount + verifiedCount + resolvedCount;
  const progressRatio = totalSteps > 0 ? Math.min(1, completedSteps / totalSteps) : 0;

  return <Card tilt className="route-card">
    <div className="card-head">
      <h2>Route</h2>
      <span className="subtle">{hasPorts ? "Sea / Air corridor" : "Ports pending"}</span>
    </div>
    <div className="card-body stack">
      <div className="route-track" tabIndex={0} aria-label={`Route from ${origin} to ${destination}`}>
        <div className="route-endpoints">
          <div><span className="route-end-label">Origin</span><strong>{origin}</strong></div>
          <div className="route-end-right"><span className="route-end-label">Destination</span><strong>{destination}</strong></div>
        </div>
        <svg className="route-svg" viewBox="0 0 420 40" role="img" aria-label={`Progress from ${origin} to ${destination}`}>
          <line x1={20} y1={20} x2={400} y2={20} className="route-line-bg" />
          <motion.line x1={20} y1={20} x2={400} y2={20} className="route-line-fill"
            initial={{ pathLength: motionDisabled ? progressRatio : 0 }}
            animate={{ pathLength: progressRatio }}
            transition={motionDisabled ? { duration: 0 } : { duration: 0.45, ease: "easeOut" }} />
          <circle cx={20} cy={20} r={5.5} className="route-dot route-dot-origin" />
          <circle cx={400} cy={20} r={5.5} className={`route-dot ${progressRatio >= 1 ? "route-dot-done" : "route-dot-dest"}`} />
        </svg>
      </div>
      <p className="subtle num text-xs">
        {docs.length === 0 && issues.length === 0
          ? "No documents or issues recorded yet"
          : `${extractedCount}/${docs.length} docs extracted · ${verifiedCount}/${docs.length} docs verified · ${resolvedCount}/${issues.length} issues resolved`}
      </p>
    </div>
  </Card>;
}

export function Workspace({id, sourceDocumentId}: {id:number; sourceDocumentId?:number}) {
  const load = useCallback(() => api.getShipment(id), [id]);
  const state = useData(load);
  const [tab, setTab] = useState<typeof tabs[number]>(sourceDocumentId ? "Fields" : "Documents");
  const [target, setTarget] = useState<FieldTarget | null>(sourceDocumentId ? {documentId:sourceDocumentId} : null);
  const [rev, setRev] = useState(0);
  const [overview, setOverview] = useState<{docs: Document[]; issues: Issue[]; verifiedMap: Record<number, DocVerification>}>({
    docs: [], issues: [], verifiedMap: {},
  });
  useEffect(() => {
    let active = true;
    Promise.all([api.listDocuments(id).catch(() => []), api.listIssues(id).catch(() => [])])
      .then(async ([docs, issues]) => {
        const extractedDocs = docs.filter(d => d.status === "extracted");
        const fieldLists = await Promise.all(extractedDocs.map(d => api.getFields(d.id).catch(() => [])));
        if (!active) return;
        const verifiedMap: Record<number, DocVerification> = {};
        extractedDocs.forEach((doc, index) => {
          const list = fieldLists[index] ?? [];
          const verifiedCount = list.filter(f => Boolean(f.verified_by)).length;
          verifiedMap[doc.id] = {
            verified: list.length > 0 && verifiedCount === list.length,
            verifiedCount,
            totalCount: list.length,
          };
        });
        setOverview({docs, issues, verifiedMap});
      });
    return () => { active = false; };
  }, [id, rev]);
  const refreshOverview = useCallback(() => setRev(r => r + 1), []);
  const reduced = useMotionDisabled();
  const s = state.data;
  const cachedRef = getCachedShipmentRef(id);
  useEffect(() => {
    if (s) cacheShipmentRef(s.id, s.ref);
  }, [s]);
  function openFields(documentId:number, fieldId?:number) {
    setTarget({documentId, fieldId});
    setTab("Fields");
  }
  const refTitle = s?.ref ?? cachedRef;
  return <>
    <Link href="/shipments" className="inline-link breadcrumb"><ArrowLeft size={14} className="inline mr-1" aria-hidden/> Shipments</Link>
    {refTitle && !state.error && (
      <header className="page-head">
        <div>
          <motion.h1 key="shipment-ref-heading" layoutId={reduced ? undefined : `shipment-ref-${id}`}
            style={{ display: "inline-block" }}
            transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}>{refTitle}</motion.h1>
          {s && <div className="attributes"><span>{s.client_name ?? `Client ${s.client_id}`}</span><span>{s.cargo_type}</span>
            {(s.dest_port || s.dest_country) && <span>{[s.dest_port,s.dest_country].filter(Boolean).join(", ")}</span>}
            <span className="num"><CalendarClock size={15} aria-hidden/> {s.filing_deadline ? `${deadlineLabel(s.filing_deadline)} IST` : "No filing deadline"}</span></div>}
        </div>
        {s && <BuyerHistory id={id}/>}
      </header>
    )}
    {state.loading ? <Card><Skeleton label="Loading shipment"/></Card> : state.error ? <Card><ErrorState message={state.error} retry={state.reload}/></Card> : s && <>
      <div className="overview-grid">
        <DocumentStack docs={overview.docs} issues={overview.issues} verifiedMap={overview.verifiedMap} onOpen={docId => openFields(docId)}/>
        <RouteProgress shipment={s} docs={overview.docs} issues={overview.issues} verifiedMap={overview.verifiedMap}/>
      </div>
      <Tabs items={tabs} value={tab} onChange={setTab}/>
      <div id="workspace-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "Documents" ? <Documents id={id} onOpen={openFields} onChanged={refreshOverview}/> : tab === "Fields" ? <Fields id={id} target={target} select={setTarget} onChanged={refreshOverview}/> : tab === "Compare" ? <Compare id={id} openFields={openFields}/> : tab === "Issues" ? <Issues id={id} onChanged={refreshOverview}/> : tab === "Incentives" ? <Incentives id={id} goIssues={() => setTab("Issues")}/> : tab === "Generate" ? <Generate id={id} goIssues={() => setTab("Issues")} openFields={documentId => openFields(documentId)}/>
          : <Timeline id={id}/>}
      </div>
    </>}
  </>;
}
