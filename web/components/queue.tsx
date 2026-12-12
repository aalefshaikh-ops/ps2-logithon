"use client";
import {useEffect, useLayoutEffect, type MouseEvent} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {RefreshCw} from "lucide-react";
import {api, type Severity} from "@/lib/api";
import {deadlineLabel, relativeDeadline} from "@/lib/format";
import {cacheQueueRows, cacheShipmentRef, getCachedQueueRows, getQueueScroll, saveQueueScroll} from "@/lib/nav-state";
import {useData, useNow} from "@/lib/use-data";
import {LayoutGroup, motion} from "motion/react";
import {Badge, Button, Card, EmptyState, ErrorState, Money, Skeleton, Table, TweenNumber, useMotionDisabled} from "@/components/ui";

const severities: Severity[] = ["high", "medium", "low"];

function deadlineMs(iso: string | null | undefined): number {
  if (!iso) return Number.POSITIVE_INFINITY;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? Number.POSITIVE_INFINITY : ms;
}

export function Queue() {
  const state = useData(api.getQueue);
  const now = useNow(30000);
  const router = useRouter();
  const reduced = useMotionDisabled();
  const source = state.data ?? getCachedQueueRows();
  useEffect(() => {
    if (state.data) cacheQueueRows(state.data);
  }, [state.data]);
  useEffect(() => {
    const onScroll = () => saveQueueScroll(window.scrollY);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useLayoutEffect(() => {
    const saved = getQueueScroll();
    if (saved > 0) window.scrollTo(0, saved);
  }, []);
  const rows = source
    ? [...source].sort((a, b) => {
        const diff = deadlineMs(a.shipment.filing_deadline) - deadlineMs(b.shipment.filing_deadline);
        return diff !== 0 ? diff : a.shipment.id - b.shipment.id;
      })
    : undefined;
  // Row click navigates; ignore clicks that land on the link itself.
  const go = (id: number, ref: string) => (e: MouseEvent) => {
    if (!(e.target as HTMLElement).closest("a,button")) {
      cacheShipmentRef(id, ref);
      saveQueueScroll(window.scrollY);
      router.push(`/shipments/${id}`);
    }
  };
  return <>
    <header className="page-head"><div><h1>Shipment queue</h1><p>Review shipments by filing deadline and incentive exposure.</p></div>
      <Button onClick={state.reload}><RefreshCw size={14} aria-hidden/> Refresh</Button>
    </header>
    <Card tilt>
      <div className="card-head"><h2>Active shipments</h2>{rows && <span className="subtle num">{rows.length} in queue</span>}</div>
      {state.error && rows && <p className="card-body error-text" role="alert">Refresh failed, showing the last result. {state.error}</p>}
      {state.loading && !rows ? <Skeleton label="Loading queue"/> : state.error && !rows ? <ErrorState message={state.error} retry={state.reload}/>
      : !rows?.length ? <EmptyState title="Queue is empty" message="Active shipments will appear here."/>
      : <Table label="Active shipments" wide="queue-table cards-sm">
        <thead><tr>{["Shipment","Client","Cargo","Deadline (IST)","Open issues","₹ exposure","Next action"].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
        <tbody><LayoutGroup>{rows.map(row => {
          const s = row.shipment;
          const due = relativeDeadline(s.filing_deadline, now);
          return <motion.tr key={s.id} layout={reduced ? false : "position"}
            transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
            className="row-link" onClick={go(s.id, s.ref)}>
            <td data-label="Shipment"><Link href={`/shipments/${s.id}`} className="inline-link" onClick={() => { cacheShipmentRef(s.id, s.ref); saveQueueScroll(window.scrollY); }}>
              <motion.span layoutId={reduced ? undefined : `shipment-ref-${s.id}`}
                style={{ display: "inline-block" }}
                transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}>
                {s.ref}
              </motion.span>
            </Link>{s.dest_port && <div className="subtle text-xs mt-1">{s.dest_port}</div>}</td>
            <td className="nowrap" data-label="Client">{s.client_name ?? `Client ${s.client_id}`}</td><td className="nowrap" data-label="Cargo">{s.cargo_type}</td>
            <td className="num nowrap" data-label="Deadline">{deadlineLabel(s.filing_deadline)}{due && <div className={due.urgent ? "due-urgent" : "subtle"}>{due.text}</div>}</td>
            <td data-label="Open issues">{row.open_issues === 0 ? <span className="subtle">None</span> : <div className="actions">{severities.filter(k => row.open_issues_by_severity[k] > 0).map(k =>
              <Badge key={k} tone={k}><span className="num"><TweenNumber value={row.open_issues_by_severity[k]}/></span> {k}</Badge>)}</div>}</td>
            <td data-label="₹ exposure"><Money value={row.exposure_inr} illustrative={row.exposure_inr > 0}/></td>
            <td data-label="Next action">{row.next_action}</td>
          </motion.tr>;
        })}</LayoutGroup></tbody>
      </Table>}
    </Card>
  </>;
}
