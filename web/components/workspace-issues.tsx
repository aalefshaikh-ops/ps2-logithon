"use client";
import Link from "next/link";
import {useCallback, useState, type FormEvent} from "react";
import {ApiError, api, USE_MOCKS, type Document, type Issue} from "@/lib/api";
import {fieldLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {useToast} from "@/components/toast";
import {AnimatePresence, LayoutGroup, motion} from "motion/react";
import {Badge, Button, Card, docName, DocTypeChip, EmptyState, ErrorState, Money, Skeleton, TweenNumber, useMotionDisabled} from "@/components/ui";

const moneyFields = new Set(["fob_value","total_value","unit_price","quantity","currency","hs_code"]);
const groups = [
  {title:"Open", statuses:["open","fix_suggested"]},
  {title:"Pending approval", statuses:["pending_approval"]},
  {title:"Resolved", statuses:["resolved"]},
  {title:"Dismissed", statuses:["dismissed"]},
];

function IssueCard({issue, docs, update}: {issue:Issue; docs:Document[]; update:(issue:Issue)=>void}) {
  const toast = useToast();
  const [form, setForm] = useState<"edit"|"dismiss"|null>(null);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [requestUnavailable, setRequestUnavailable] = useState(USE_MOCKS);
  const actionable = issue.status === "open" || issue.status === "fix_suggested";
  const requiresApproval = issue.field_key !== null && moneyFields.has(issue.field_key);
  const title = issue.kind === "wrong_document" ? "Possible wrong shipment" : issue.field_key ? fieldLabel(issue.field_key) : issue.required_doc_type ? docName(issue.required_doc_type) : "Document";
  const source = docs.find(doc => doc.id === issue.suggestion_document_id)?.doc_type
    ?? issue.values_json.find(value => value.document_id === issue.suggestion_document_id)?.doc_type;

  async function act(action:"suggest"|"accept"|"dismiss"|"request", value?:string) {
    setFeedback(""); setError("");
    if (USE_MOCKS) { setFeedback("Preview only. No issue or approval was changed."); return; }
    setBusy(true);
    try {
      if (action === "suggest") { update(await api.suggestIssue(issue.id)); toast("Fix suggested. Review the cited source."); }
      if (action === "accept") {
        const result = await api.acceptIssue(issue.id, "Export desk", value);
        update(result.issue);
        toast(result.approval ? "Sent for approval." : "Fix accepted and recorded.");
        await Promise.allSettled([api.getRecord(issue.shipment_id), api.getQueue()]);
      }
      if (action === "dismiss" && value) { update(await api.dismissIssue(issue.id, value)); toast("Issue dismissed with reason."); }
      if (action === "request") {
        const message = await api.requestFromClient(issue.id);
        setFeedback(message.channel === "simulated" ? "Request logged in the simulated channel." : "Request sent.");
      }
      setForm(null);
    } catch (error) {
      if (action === "request" && error instanceof ApiError && [404,501].includes(error.status)) {
        setRequestUnavailable(true);
      } else { setError(error instanceof Error ? error.message : "Could not update the issue."); toast("Could not update the issue.", "danger"); }
    } finally {setBusy(false);}
  }
  function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = String(new FormData(event.currentTarget).get("value")).trim();
    if (!value) {setError(form === "dismiss" ? "Enter a reason." : "Enter a value."); return;}
    void act(form === "dismiss" ? "dismiss" : "accept", value);
  }

  return <Card tilt className="issue-card">
    <div className="card-head"><div className="actions"><h2>{title}</h2>
      <Badge tone={issue.severity}>{issue.severity}</Badge><Badge>{issue.kind.replaceAll("_"," ")}</Badge>
      {issue.status === "pending_approval" && <><Badge tone="warning">Needs approval</Badge><Link href="/approvals" className="inline-link text-xs">View approvals</Link></>}
    </div>{issue.inr_impact !== null && <Money value={issue.inr_impact} illustrative/>}</div>
    <div className="card-body">
      {issue.values_json.length > 0 && <ul className="findings">{issue.values_json.map(v => <li key={v.document_id}>
        <DocTypeChip type={v.doc_type}/><div><span className="num">{v.value ?? "Missing"}</span>
          {v.source_snippet && <small className="subtle">{v.source_snippet}</small>}</div>
      </li>)}</ul>}
      {issue.note && <p className="subtle">{issue.note}</p>}
      {issue.kind === "missing_document" && issue.status === "resolved" && <p className="subtle">Resolved: document received</p>}
      {(issue.suggestion_method || issue.suggested_value !== null) && <div className="suggestion-panel">
        <div className="actions"><strong>Suggested value</strong><span className="num">{issue.suggested_value ?? "—"}</span>
          {source && <DocTypeChip type={source}/>}
          {issue.suggestion_method && <Badge tone="info">{issue.suggestion_method === "llm" ? "AI" : "Rule-based"}</Badge>}
        </div>
        {issue.suggestion_reason && <p className="subtle">{issue.suggestion_reason}</p>}
      </div>}
      {issue.resolution_json && <p className="mt-2"><strong>Recorded value</strong> <span className="num">{issue.resolution_json.value}</span></p>}
      {actionable && <div className="actions mt-2">
        {issue.kind === "wrong_document"
          ? <p className="subtle">Open the Documents tab to use the file anyway or move it.</p>
          : issue.kind === "missing_document"
          ? <span title={requestUnavailable ? "WhatsApp agent coming" : undefined}
              tabIndex={requestUnavailable ? 0 : undefined} aria-label={requestUnavailable ? "WhatsApp agent coming" : undefined}>
            <Button disabled={busy || requestUnavailable} onClick={() => void act("request")}>Request from client</Button>
          </span>
          : <>
            <Button disabled={busy} onClick={() => void act("suggest")}>Suggest fix</Button>
            {issue.status === "fix_suggested" && issue.suggested_value !== null && <Button variant="primary" disabled={busy}
              onClick={() => void act("accept")}>{requiresApproval ? "Send for approval" : "Accept"}</Button>}
            {issue.field_key && <Button disabled={busy} onClick={() => {setForm("edit"); setError("");}}>Edit value</Button>}
          </>}
        {issue.kind !== "wrong_document" && <Button variant="quiet" disabled={busy} onClick={() => {setForm("dismiss"); setError("");}}>Dismiss</Button>}
      </div>}
      {actionable && form && <form className="stack suggestion-panel" onSubmit={submit} key={form}>
        <label className="form-field">{form === "dismiss" ? "Dismissal reason" : "Value to accept"}
          <input className="input" name="value" required defaultValue={form === "edit" ? issue.suggested_value ?? "" : ""}/>
        </label>
        <div className="actions"><Button type="submit" variant="primary" disabled={busy}>
          {form === "dismiss" ? "Confirm dismissal" : requiresApproval ? "Send edited value for approval" : "Accept edited value"}</Button>
          <Button variant="quiet" onClick={() => setForm(null)} disabled={busy}>Cancel</Button></div>
      </form>}
      {feedback && <p role="status" className="subtle mt-2">{feedback}</p>}
      {error && <p role="alert" className="error-text mt-2">{error}</p>}
    </div>
  </Card>;
}

export function Issues({id, onChanged}: {id:number; onChanged?:()=>void}) {
  const load = useCallback(() => Promise.all([api.listIssues(id),api.listDocuments(id)]), [id]);
  const state = useData(load);
  const [updates, setUpdates] = useState<Record<number,Issue>>({});
  const reduced = useMotionDisabled();
  if (state.loading) return <Card><Skeleton/></Card>;
  if (state.error) return <Card><ErrorState message={state.error} retry={state.reload}/></Card>;
  const [issues, docs] = state.data ?? [[],[]];
  if (!issues.length) return <Card><EmptyState title="No issues found"/></Card>;
  const current = issues.map(issue => updates[issue.id] ?? issue);
  const onUpdate = (next: Issue) => { setUpdates(old => ({...old, [next.id]: next})); onChanged?.(); };
  return <LayoutGroup><div className="stack">{groups.map(group => {
    const rows = current.filter(issue => group.statuses.includes(issue.status));
    if (!rows.length && group.title !== "Open") return null;
    if (!rows.length && group.title === "Open") return null;
    const isOpenGroup = group.title === "Open";
    const isApprovalFlow = group.title === "Pending approval" || group.title === "Resolved";
    return <motion.section key={group.title} layout={reduced ? false : "position"} className="stack" aria-label={group.title}
      transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}>
      <div className="actions"><h2>{group.title}</h2><Badge><TweenNumber value={rows.length}/></Badge></div>
      {isOpenGroup ? <AnimatePresence initial={false}>{rows.map(issue => (
        <motion.div key={issue.id} layout={reduced ? false : "position"}
          exit={reduced ? undefined : { opacity: 0, height: 0, overflow: "hidden" }}
          transition={reduced ? { duration: 0 } : { duration: 0.25, ease: "easeOut" }}>
          <IssueCard issue={issue} docs={docs} update={onUpdate}/>
        </motion.div>
      ))}</AnimatePresence>
      : rows.map(issue => (
        <motion.div key={issue.id} layout={!reduced} layoutId={!reduced && isApprovalFlow ? `approved-issue-${issue.id}` : undefined}
          transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}>
          <IssueCard issue={issue} docs={docs} update={onUpdate}/>
        </motion.div>
      ))}
    </motion.section>;
  })}</div></LayoutGroup>;
}
