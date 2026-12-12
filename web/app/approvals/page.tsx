"use client";
import {useState, type FormEvent} from "react";
import {useToast} from "@/components/toast";
import Link from "next/link";
import {ArrowRight, Check, X} from "lucide-react";
import {api, type Approval} from "@/lib/api";
import {fieldLabel, filename} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {AnimatePresence, motion} from "motion/react";
import {Button, Card, DocTypeChip, Drawer, EmptyState, ErrorState, Money, Skeleton, Table, useMotionDisabled} from "@/components/ui";

async function load() {
  const pending = await api.listApprovals("pending");
  if (!pending.length) return [];
  const [shipments, documents] = await Promise.all([
    api.listShipments(),
    Promise.all(pending.map(row => row.source_document_id
      ? api.getDocument(row.source_document_id).catch(() => null)
      : Promise.resolve(null))),
  ]);
  const fallback = documents.some(doc => !doc)
    ? (await Promise.all(shipments.map(s => api.listIssues(s.id, "pending_approval")))).flat()
    : [];
  return pending.map((approval, index) => {
    const doc = documents[index];
    const shipmentId = doc?.shipment_id ?? fallback.find(issue => issue.id === approval.issue_id)?.shipment_id;
    return {approval, doc, shipment:shipments.find(s => s.id === shipmentId)};
  });
}
export default function ApprovalsPage() {
  const state = useData(load);
  const toast = useToast();
  const reduced = useMotionDisabled();
  const [choice, setChoice] = useState<{approval: Approval; decision:"approve"|"reject"} | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  async function decide(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!choice) return;
    const note = String(new FormData(event.currentTarget).get("note")).trim();
    setBusy(true); setError("");
    try {
      const result = await api.decideApproval(choice.approval.id, choice.decision, "Export desk", note);
      const id = result.issue.shipment_id;
      await Promise.allSettled([api.listIssues(id), api.getRecord(id), api.getQueue()]);
      setNotice(result.approval.status === "approved" ? "Change approved." : "Change rejected.");
      toast(result.approval.status === "approved" ? "Change approved and recorded." : "Change rejected and recorded.");
      setChoice(null); state.reload();
    } catch (error) {setError(error instanceof Error ? error.message : "Could not save decision."); toast("Could not save the decision.", "danger");}
    finally {setBusy(false);}
  }
  return <>
    <header className="page-head"><div><h1>Approvals</h1><p>Review proposed changes to money-affecting fields.</p></div></header>
    {notice && <p role="status" className="subtle mb-3">{notice}</p>}
    <Card><div className="card-head"><h2>Pending decisions</h2></div>
      {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
      : !state.data?.length ? <EmptyState title="No pending approvals"/>
      : <Table label="Pending approvals" wide="tight-table cards-sm"><thead><tr>{["Shipment","Field","Proposed change","₹ impact","Evidence","Decision"].map(t => <th scope="col" key={t}>{t}</th>)}</tr></thead>
        <tbody><AnimatePresence initial={false}>{state.data.map(({approval,doc,shipment}) => <motion.tr key={approval.id} layout={reduced ? false : "position"}
          exit={reduced ? undefined : { opacity: 0 }} transition={reduced ? { duration: 0 } : { duration: 0.25, ease: "easeOut" }}>
          <td data-label="Shipment">{shipment ? <Link href={`/shipments/${shipment.id}`} className="inline-link">{shipment.ref}</Link> : "—"}</td>
          <td data-label="Field"><strong>{fieldLabel(approval.field_key)}</strong></td>
          <td data-label="Change"><div className="actions num">{approval.before_value ?? "—"} <ArrowRight size={14} aria-label="to"/> {approval.after_value ?? "—"}</div></td>
          <td data-label="₹ impact"><Money value={approval.inr_impact} illustrative/></td>
          <td data-label="Evidence">{doc ? <Link className="inline-link actions" href={`/shipments/${doc.shipment_id}?document=${doc.id}`}>
            <DocTypeChip type={doc.doc_type}/>{filename(doc.file_path)}
          </Link> : "—"}</td>
          <td data-label="Decision"><div className="actions"><Button variant="primary" onClick={() => {setError(""); setChoice({approval,decision:"approve"});}}><Check size={14}/> Approve</Button>
            <Button onClick={() => {setError(""); setChoice({approval,decision:"reject"});}}><X size={14}/> Reject</Button></div></td>
        </motion.tr>)}</AnimatePresence></tbody></Table>}
    </Card>
    <Drawer open={Boolean(choice)} onClose={() => setChoice(null)} title={choice?.decision === "reject" ? "Reject change" : "Approve change"}>
      {choice && <form className="stack" onSubmit={decide}>
        <div><strong>{fieldLabel(choice.approval.field_key)}</strong><p className="num">{choice.approval.before_value ?? "—"} → {choice.approval.after_value ?? "—"}</p></div>
        <label className="form-field">Decision note<textarea className="input" name="note" maxLength={500} rows={3}/></label>
        {error && <p role="alert" className="error-text">{error}</p>}
        <div className="actions"><Button type="submit" variant="primary" disabled={busy}>{busy ? "Saving…" : "Confirm decision"}</Button>
          <Button onClick={() => setChoice(null)}>Cancel</Button></div>
      </form>}
    </Drawer>
  </>;
}
