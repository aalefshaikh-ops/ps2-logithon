"use client";
import {useEffect, useLayoutEffect, useState, type MouseEvent} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {RefreshCw} from "lucide-react";
import {api, type Severity} from "@/lib/api";
import {deadlineLabel, relativeDeadline} from "@/lib/format";
import {cacheQueueRows, cacheShipmentRef, getCachedQueueRows, getQueueScroll, saveQueueScroll} from "@/lib/nav-state";
import {useData, useNow} from "@/lib/use-data";
import {LayoutGroup, motion} from "motion/react";
import {Badge, Button, Card, EmptyState, ErrorState, Money, Skeleton, Table, TweenNumber, formatRupees, useMotionDisabled} from "@/components/ui";

const severities: Severity[] = ["high", "medium", "low"];

function deadlineMs(iso: string | null | undefined): number {
  if (!iso) return Number.POSITIVE_INFINITY;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? Number.POSITIVE_INFINITY : ms;
}

function formatCountdown(targetMs: number, nowMs: number): string {
  const diff = targetMs - nowMs;
  if (diff <= 0) return "0d 00h 00m 00s";
  const totalSec = Math.floor(diff / 1000);
  const days = Math.floor(totalSec / 86400);
  const hours = Math.floor((totalSec % 86400) / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${days}d ${pad(hours)}h ${pad(mins)}m ${pad(secs)}s`;
}

function useSecondTicker(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    let timer: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (timer !== null || document.hidden) return;
      setNow(Date.now());
      timer = setInterval(() => {
        if (!document.hidden) setNow(Date.now());
      }, 1000);
    };
    const stop = () => {
      if (timer !== null) {
        clearInterval(timer);
        timer = null;
      }
    };
    const onVis = () => {
      if (document.hidden) stop();
      else start();
    };
    start();
    document.addEventListener("visibilitychange", onVis);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [active]);
  return now;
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
  const nextDeadlineRow = rows?.find(r => Number.isFinite(deadlineMs(r.shipment.filing_deadline)));
  const nextDeadlineMs = nextDeadlineRow ? deadlineMs(nextDeadlineRow.shipment.filing_deadline) : null;
  const tickNow = useSecondTicker(nextDeadlineMs !== null);
  const highRowIds = new Set(
    (rows ?? []).filter(r => r.open_issues_by_severity.high > 0).slice(0, 4).map(r => r.shipment.id)
  );
  const totalOpenIssues = rows ? rows.reduce((sum, r) => sum + r.open_issues, 0) : 0;
  const hasExposure = Boolean(rows && rows.some(r => typeof r.exposure_inr === "number"));
  const totalExposure = rows ? rows.reduce((sum, r) => sum + (r.exposure_inr ?? 0), 0) : 0;
  const commandTiles = rows ? [
    { key: "shipments", label: "Shipments", value: <span className="num"><TweenNumber value={rows.length} fromZeroOnMount duration={0.6}/></span>, sub: "Active in queue" },
    { key: "issues", label: "Open issues", value: <span className="num"><TweenNumber value={totalOpenIssues} fromZeroOnMount duration={0.6}/></span>, sub: "Across active shipments" },
    ...(hasExposure ? [{ key: "risk", label: "₹ at risk", value: <span className="num command-amber"><TweenNumber value={totalExposure} format={formatRupees} fromZeroOnMount duration={0.6}/></span>, sub: "Estimated exposure" }] : []),
    ...(nextDeadlineMs !== null && nextDeadlineRow ? [{ key: "deadline", label: "Next filing deadline", value: <span className="num">{formatCountdown(nextDeadlineMs, tickNow)}</span>, sub: `${nextDeadlineRow.shipment.ref} · ${deadlineLabel(nextDeadlineRow.shipment.filing_deadline)} IST` }] : []),
  ] : [];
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
    {commandTiles.length > 0 && <div className="command-strip" role="region" aria-label="Queue summary">
      {commandTiles.map((tile, index) => (
        <Card key={tile.key} className="command-tile" tilt staggerIndex={index}>
          <span className="command-label">{tile.label}</span>
          <strong className="command-value">{tile.value}</strong>
          <span className="command-sub num">{tile.sub}</span>
        </Card>
      ))}
    </div>}
    <Card tilt staggerIndex={commandTiles.length}>
      <div className="card-head"><h2>Active shipments</h2>{rows && <span className="subtle num">{rows.length} in queue</span>}</div>
      {state.error && rows && <p className="card-body error-text" role="alert">Refresh failed, showing the last result. {state.error}</p>}
      {state.loading && !rows ? <Skeleton label="Loading queue"/> : state.error && !rows ? <ErrorState message={state.error} retry={state.reload}/>
      : !rows?.length ? <EmptyState title="Queue is empty" message="Active shipments will appear here."/>
      : <Table label="Active shipments" wide="queue-table cards-sm">
        <thead><tr>{["Shipment","Client","Cargo","Deadline (IST)","Open issues","₹ exposure","Next action"].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
        <tbody><LayoutGroup>{rows.map(row => {
          const s = row.shipment;
          const due = relativeDeadline(s.filing_deadline, now);
          const hasHigh = row.open_issues_by_severity.high > 0;
          const pulseHigh = highRowIds.has(s.id);
          return <motion.tr key={s.id} layout={reduced ? false : "position"}
            transition={reduced ? { duration: 0 } : { duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
            className={`row-link${hasHigh ? " row-high" : ""}`} onClick={go(s.id, s.ref)}>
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
              <Badge key={k} tone={k} pulse={k === "high" && pulseHigh}><span className="num"><TweenNumber value={row.open_issues_by_severity[k]}/></span> {k}</Badge>)}</div>}</td>
            <td data-label="₹ exposure"><Money value={row.exposure_inr} illustrative={row.exposure_inr > 0}/></td>
            <td data-label="Next action">{row.next_action}</td>
          </motion.tr>;
        })}</LayoutGroup></tbody>
      </Table>}
    </Card>
  </>;
}
