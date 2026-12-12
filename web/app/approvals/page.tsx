"use client";
import {useState, type FormEvent} from "react";
import {ArrowRight, Check, X} from "lucide-react";
import {api, type Approval} from "@/lib/api";
import {fieldLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Button, Card, Drawer, EmptyState, ErrorState, Money, Skeleton, Table} from "@/components/ui";

const load = () => api.listApprovals("pending");
export default function ApprovalsPage() {
  const state = useData(load);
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
      await api.decideApproval(choice.approval.id, choice.decision, "Export desk", note);
      setNotice(choice.decision === "approve" ? "Change approved." : "Change rejected.");
      setChoice(null); state.reload();
    } catch (error) {setError(error instanceof Error ? error.message : "Could not save decision.");}
    finally {setBusy(false);}
  }
  return <>
    <header className="page-head"><div><h1>Approvals</h1><p>Review proposed changes to money-affecting fields.</p></div></header>
    {notice && <p role="status" className="subtle mb-3">{notice}</p>}
    <Card><div className="card-head"><h2>Pending decisions</h2></div>
      {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
      : !state.data?.length ? <EmptyState title="No pending approvals"/>
      : <Table label="Pending approvals" wide="tight-table"><thead><tr>{["Field","Proposed change","₹ impact","Requested by","Decision"].map(t => <th scope="col" key={t}>{t}</th>)}</tr></thead>
        <tbody>{state.data.map(approval => <tr key={approval.id}>
          <td><strong>{fieldLabel(approval.field_key)}</strong></td>
          <td><div className="actions num">{approval.before_value ?? "—"} <ArrowRight size={14} aria-label="to"/> {approval.after_value ?? "—"}</div></td>
          <td><Money value={approval.inr_impact} illustrative/></td><td>{approval.requested_by ?? "—"}</td>
          <td><div className="actions"><Button onClick={() => {setError(""); setChoice({approval,decision:"approve"});}}><Check size={14}/> Approve</Button>
            <Button onClick={() => {setError(""); setChoice({approval,decision:"reject"});}}><X size={14}/> Reject</Button></div></td>
        </tr>)}</tbody></Table>}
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
