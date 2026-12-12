"use client";
import {Fragment, useCallback, useState, type MouseEvent} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ChevronDown, ChevronRight, RefreshCw} from "lucide-react";
import {LayoutGroup, motion} from "motion/react";
import {api, type PriorityState, type QueueItem, type Severity} from "@/lib/api";
import {deadlineLabel, relativeDeadline, timeLabel} from "@/lib/format";
import {useData, useLiveData, useNow} from "@/lib/use-data";
import {Badge, Button, Card, EmptyState, ErrorState, Money, PriorityChip, Skeleton, Table, TweenNumber, useMotionDisabled} from "@/components/ui";

const severities: Severity[] = ["high", "medium", "low"];
// The first history entry has before = {score: null, level: null}: the shipment was not ranked yet.
const stateText = (s: PriorityState | null) => !s || s.score === null || s.level === null ? "unranked" : `${s.level} · ${s.score.toFixed(2)}`;

// Business summary for the whole queue. Every figure is summed from the /queue rows; nothing is estimated here.
function QueueImpact({rows}: {rows: QueueItem[]}) {
  const sum = (pick: (r: QueueItem) => number | null | undefined) => rows.reduce((total, r) => total + (pick(r) ?? 0), 0);
  const tiles = [
    {label: "Incentive at risk", value: <Money value={sum(r => r.exposure_inr)} illustrative/>},
    {label: "Shipments needing action", value: <TweenNumber value={rows.filter(r => r.level === "P0" || r.level === "P1").length}/>},
    {label: "High-severity issues", value: <TweenNumber value={sum(r => r.open_issues_by_severity?.high)}/>},
    {label: "Documents cross-checked", value: <TweenNumber value={sum(r => r.documents_checked)}/>},
  ];
  return <section className="command-strip impact-strip" aria-label="Queue summary">
    {tiles.map(t => <div className="card command-tile" key={t.label}><span className="command-label">{t.label}</span><span className="command-value">{t.value}</span></div>)}
  </section>;
}

function History({id}: {id: number}) {
  const state = useData(useCallback(() => api.getPriorityHistory(id), [id]));
  return <div className="rank-history">
    <h3>Priority history</h3>
    {state.loading ? <p className="subtle">Loading history…</p> : state.error ? <p className="error-text" role="alert">{state.error}</p>
    : !state.data?.length ? <p className="subtle">No priority changes recorded yet.</p>
    : <ul>{state.data.slice(0, 5).map(h => <li key={h.id}>
      <time className="num subtle" dateTime={h.ts}>{timeLabel(h.ts)}</time>
      <span className="num">{stateText(h.before)} → {stateText(h.after)}</span>
      {h.after?.next_action && <span className="subtle">{h.after.next_action}</span>}
      <span className="subtle">{h.actor}</span>
    </li>)}</ul>}
  </div>;
}

function Why({row}: {row: QueueItem}) {
  return <>
    <strong>Why this rank</strong>
    {row.override && <p className="rank-override"><Badge tone="p0">Override · min {row.override.min_level}</Badge> {row.override.reason}</p>}
    <div className="rank-grid">{row.factors.map(f => <div key={f.key}>
      <div className="rank-label"><span>{f.label}</span><span className="num">{f.value}/100</span></div>
      <progress max={100} value={f.value} aria-label={`${f.label} score`}/>
      <p className="subtle text-xs"><span className="num">{Math.round(f.weight * 100)}%</span> weight · <span className="num">+{f.contribution.toFixed(2)}</span> pts · {f.detail}</p>
    </div>)}</div>
    <History id={row.shipment.id}/>
  </>;
}

export function Queue() {
  const state = useLiveData(api.getQueue, 15000);
  const now = useNow(30000);
  const router = useRouter();
  const reduced = useMotionDisabled();
  const [open, setOpen] = useState<number | null>(null);
  const rows = state.data ? [...state.data].sort((a, b) => b.score - a.score) : undefined;
  const highRowIds = new Set(
    (rows ?? []).filter(r => r.open_issues_by_severity.high > 0).slice(0, 4).map(r => r.shipment.id)
  );
  // Row click navigates; ignore clicks that land on the link or the expand button themselves.
  const go = (id: number) => (e: MouseEvent) => { if (!(e.target as HTMLElement).closest("a,button")) router.push(`/shipments/${id}`); };
  return <>
    <header className="page-head"><div><h1>Priority queue</h1><p>Review shipments by filing risk and incentive exposure. Refreshes every 15 seconds.</p></div>
      <Button onClick={state.reload}><RefreshCw size={14} aria-hidden/> Refresh</Button>
    </header>
    {state.loading ? <Skeleton label="Loading summary"/> : rows && <QueueImpact rows={rows}/>}
    <Card tilt>
      <div className="card-head"><h2>Active shipments</h2>{rows && <span className="subtle num">{rows.length} in queue</span>}</div>
      {state.error && rows && <p className="card-body error-text" role="alert">Refresh failed, showing the last result. {state.error}</p>}
      {state.loading ? <Skeleton label="Loading queue"/> : state.error && !rows ? <ErrorState message={state.error} retry={state.reload}/>
      : !rows?.length ? <EmptyState title="Queue is empty" message="Active shipments will appear here."/>
      : <LayoutGroup><Table label="Ranked shipments" wide="queue-table cards-sm">
        <thead><tr>{["", "Priority","Shipment","Client","Cargo","Deadline (IST)","Open issues","₹ exposure","Next action"].map((label,i) => <th scope="col" key={i}>{label || <span className="sr-only">Rank explanation</span>}</th>)}</tr></thead>
        <tbody>{rows.map(row => {
          const s = row.shipment;
          const expanded = open === s.id;
          const Chevron = expanded ? ChevronDown : ChevronRight;
          const due = relativeDeadline(s.filing_deadline, now);
          const hasHigh = row.open_issues_by_severity.high > 0;
          const pulseHigh = highRowIds.has(s.id);
          return <Fragment key={s.id}>
            <motion.tr layout={reduced ? false : "position"}
              transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
              className={`row-link${hasHigh ? " row-high" : ""}`} onClick={go(s.id)}>
              <td><Button variant="quiet" className="icon-button" aria-expanded={expanded} aria-controls={expanded ? `rank-${s.id}` : undefined}
                aria-label={`Why this rank for ${s.ref}`} onClick={() => setOpen(expanded ? null : s.id)}><Chevron size={17}/></Button></td>
              <td data-label="Priority"><div className="actions"><PriorityChip level={row.level}/>{row.override && <Badge tone="p0"><span title={row.override.reason}>Override</span></Badge>}</div>
                <div className="num subtle mt-1 text-xs">{row.score.toFixed(2)}</div></td>
              <td data-label="Shipment"><Link href={`/shipments/${s.id}`} className="inline-link">
                <motion.span layoutId={reduced ? undefined : `shipment-ref-${s.id}`}
                  style={{ display: "inline-block" }}
                  transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}>
                  {s.ref}
                </motion.span>
              </Link>{s.dest_port && <div className="subtle text-xs mt-1">{s.dest_port}</div>}</td>
              <td className="nowrap" data-label="Client">{s.client_name ?? `Client ${s.client_id}`}</td><td className="nowrap" data-label="Cargo">{s.cargo_type}</td>
              <td className="num nowrap" data-label="Deadline">{deadlineLabel(s.filing_deadline)}{due && <div className={due.urgent ? "due-urgent" : "subtle"}>{due.text}</div>}</td>
              <td data-label="Open issues">{row.open_issues === 0 ? <span className="subtle">None</span> : <div className="actions">{severities.filter(k => row.open_issues_by_severity[k] > 0).map(k =>
                <Badge key={k} tone={k} pulse={k === "high" && pulseHigh}><span className="num"><TweenNumber value={row.open_issues_by_severity[k]}/></span> {k}</Badge>)}</div>}</td>
              <td data-label="₹ exposure"><Money value={row.exposure_inr} illustrative={row.exposure_inr > 0}/></td>
              <td data-label="Next action">{row.next_action}</td>
            </motion.tr>
            {expanded && <tr id={`rank-${s.id}`}><td colSpan={9} className="rank-panel"><Why row={row}/></td></tr>}
          </Fragment>;
        })}</tbody>
      </Table></LayoutGroup>}
    </Card>
  </>;
}
