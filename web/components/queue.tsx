"use client";
import {Fragment, useState} from "react";
import Link from "next/link";
import {ChevronDown, ChevronRight, RefreshCw} from "lucide-react";
import {api} from "@/lib/api";
import {useData} from "@/lib/use-data";
import {deadlineLabel} from "@/lib/format";
import {Button, Card, EmptyState, ErrorState, Money, PriorityChip, Skeleton, Table} from "@/components/ui";

export function Queue() {
  const state = useData(api.getQueue);
  const [open, setOpen] = useState<number | null>(null);
  return <>
    <header className="page-head"><div><h1>Priority queue</h1><p>Review shipments by filing risk and incentive exposure.</p></div>
      <Button onClick={state.reload}><RefreshCw size={14} aria-hidden/> Refresh</Button>
    </header>
    <Card>
      <div className="card-head"><h2>Active shipments</h2>{state.data && <span className="subtle num">{state.data.length} in queue</span>}</div>
      {state.loading ? <Skeleton label="Loading queue"/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
      : !state.data?.length ? <EmptyState title="Queue is empty" message="Active shipments will appear here."/>
      : <Table label="Ranked shipments" wide="queue-table">
        <thead><tr>{["", "Priority","Shipment","Client","Cargo","Deadline (IST)","Open issues","₹ exposure","Next action"].map((label,i) => <th scope="col" key={i}>{label || <span className="sr-only">Rank explanation</span>}</th>)}</tr></thead>
        <tbody>{state.data.map(row => {
          const s = row.shipment;
          const expanded = open === s.id;
          const Chevron = expanded ? ChevronDown : ChevronRight;
          return <Fragment key={s.id}>
            <tr>
              <td><Button variant="quiet" className="icon-button" aria-expanded={expanded} aria-controls={expanded ? `rank-${s.id}` : undefined}
                aria-label={`Why this rank for ${s.ref}`} onClick={() => setOpen(expanded ? null : s.id)}><Chevron size={17}/></Button></td>
              <td><PriorityChip level={row.level}/><div className="num subtle mt-1 text-xs">{row.score.toFixed(2)}</div></td>
              <td><Link href={`/shipments/${s.id}`} className="inline-link">{s.ref}</Link>{s.dest_port && <div className="subtle text-xs mt-1">{s.dest_port}</div>}</td>
              <td>{s.client_name ?? `Client ${s.client_id}`}</td><td>{s.cargo_type}</td>
              <td className="num">{deadlineLabel(s.filing_deadline)}</td><td className="num">{row.open_issues}</td>
              <td><Money value={row.exposure_inr} illustrative={row.exposure_inr > 0}/></td>
              <td>{row.next_action}</td>
            </tr>
            {expanded && <tr id={`rank-${s.id}`}><td colSpan={9} className="rank-panel">
              <strong>Why this rank</strong>{row.override_reason && <p className="subtle">{row.override_reason}</p>}
              <div className="rank-grid">{row.factors.map(f => <div key={f.key}><div className="rank-label"><span>{f.name}</span>
                <span className="num">{f.value}/100</span></div><progress max={100} value={f.value} aria-label={f.name}/>
                <p className="subtle text-xs">{f.detail} · {Math.round(f.weight * 100)}% weight</p></div>)}</div>
            </td></tr>}
          </Fragment>;
        })}</tbody>
      </Table>}
    </Card>
  </>;
}
