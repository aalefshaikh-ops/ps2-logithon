"use client";
import {useCallback} from "react";
import {AlertTriangle, ArrowUpDown, CheckCircle2, Circle, ClipboardCheck, FilePlus2, Lightbulb, MessageSquare, ScanText, Upload, type LucideIcon} from "lucide-react";
import {api, type TimelineEntry} from "@/lib/api";
import {timeLabel} from "@/lib/format";
import {useLiveData} from "@/lib/use-data";
import {Card, EmptyState, ErrorState, Skeleton} from "@/components/ui";

function iconFor(e: TimelineEntry): [LucideIcon, string] {
  if (e.type === "message") return [MessageSquare, "Message"];
  const a = e.action ?? "";
  if (a === "document.upload") return [Upload, "Upload"];
  if (a.startsWith("document.extract") || a === "document.queue") return [ScanText, "Extraction"];
  if (a === "issue.create") return [AlertTriangle, "Issue opened"];
  if (a === "issue.resolve") return [CheckCircle2, "Issue resolved"];
  if (a.includes("suggest")) return [Lightbulb, "Suggestion"];
  if (a.startsWith("approval")) return [ClipboardCheck, "Approval"];
  if (a === "priority_changed") return [ArrowUpDown, "Priority change"];
  if (a.includes("generate")) return [FilePlus2, "Generated document"];
  return [Circle, "Event"];
}
const pretty = (raw: unknown) => {
  if (raw === null || raw === undefined || raw === "") return null;
  try { return JSON.stringify(typeof raw === "string" ? JSON.parse(raw) : raw, null, 2); } catch { return String(raw); }
};

function Entry({e}: {e: TimelineEntry}) {
  const [Icon, label] = iconFor(e);
  const before = pretty(e.before_json ?? e.before);
  const after = pretty(e.after_json ?? e.after);
  return <li className="tl-item">
    <span className="tl-icon" title={label}><Icon size={16} aria-label={label}/></span>
    <div className="min-w-0">
      <div className="tl-head"><strong>{e.title}</strong><time className="num subtle" dateTime={e.ts}>{timeLabel(e.ts)} IST</time></div>
      <p className="subtle">{e.actor}{e.type === "message" && e.channel ? ` · ${e.channel}${e.direction ? ` ${e.direction === "in" ? "from client" : "to client"}` : ""}` : ""}</p>
      {e.body && <p className="tl-body">{e.body}</p>}
      <details><summary>Details</summary>
        <dl className="tl-details"><dt>Action</dt><dd>{e.action ?? e.type}</dd>{e.entity && <><dt>Entity</dt><dd>{e.entity}{e.entity_id != null ? ` #${e.entity_id}` : ""}</dd></>}</dl>
        {(before || after) ? <div className="tl-diff">{before && <div><b>Before</b><pre>{before}</pre></div>}{after && <div><b>After</b><pre>{after}</pre></div>}</div>
          : <p className="subtle">The API does not include before/after values for this event.</p>}
      </details>
    </div>
  </li>;
}

export function Timeline({id}: {id: number}) {
  const state = useLiveData(useCallback(() => api.getTimeline(id), [id]), 15000);
  const rows = state.data ? [...state.data].sort((a, b) => (a.ts < b.ts ? 1 : a.ts > b.ts ? -1 : b.id - a.id)) : undefined;
  return <Card><div className="card-head"><h2>Timeline</h2>{rows && <span className="subtle num">{rows.length} events, newest first</span>}</div>
    {state.loading ? <Skeleton label="Loading timeline"/> : state.error && !rows ? <ErrorState message={state.error} retry={state.reload}/>
    : !rows?.length ? <EmptyState title="No activity yet" message="Uploads, extractions, issues and messages will appear here."/>
    : <ol className="tl">{rows.map(e => <Entry key={`${e.type}-${e.id}`} e={e}/>)}</ol>}
  </Card>;
}
