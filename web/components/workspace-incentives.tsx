"use client";
import {useCallback, useEffect, useRef, useState} from "react";
import {api, type IncentiveTrace} from "@/lib/api";
import {asMoney, dateLabel, fieldLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Button, Card, DocTypeChip, EmptyState, ErrorState, Money, Skeleton} from "@/components/ui";

const FOOTER = "Scenario rate — verify current Appendix 4R rate before filing.";
const statusTone = (s: string | null) => s === "verified" || s === "approved" ? "success" : "warning";

function Trace({trace, title}: {trace: IncentiveTrace; title?: string}) {
  return <div className="trace">
    {title && <h3 className="trace-title">{title}</h3>}
    <div className="trace-row"><h4>Inputs</h4>
      <ul>{trace.inputs.map(i => <li key={i.field}>
        <span className="subtle">{fieldLabel(i.field)}</span>
        <strong className="num">{i.value ?? "—"}{i.field === "fob_value" && i.currency ? ` ${i.currency}` : ""}</strong>
        {i.doc_type ? <DocTypeChip type={i.doc_type}/> : <Badge>Entered value</Badge>}
        {i.shipment_field_status && <Badge tone={statusTone(i.shipment_field_status)}>{i.shipment_field_status}</Badge>}
      </li>)}</ul></div>
    {trace.rule ? <div className="trace-row"><h4>Rule</h4>
      <p><strong>{trace.rule.scheme}</strong> · HS prefix <span className="num">{trace.rule.hs_prefix}</span> · rate <span className="num">{trace.rule.rate_pct}%</span> · effective <span className="num">{dateLabel(trace.rule.effective_from)}</span></p>
      <p className="subtle">{trace.rule.source_ref}{trace.rule.note ? ` (${trace.rule.note})` : ""}</p></div> : null}
    {trace.fx ? <div className="trace-row"><h4>Exchange rate</h4>
      <p>{trace.fx.pair} <strong className="num">{trace.fx.rate.toFixed(2)}</strong> <Badge tone="warning">{trace.fx.note}</Badge></p></div> : null}
    {trace.formula && <div className="trace-row"><h4>Formula</h4><code className="formula num">{trace.formula}</code></div>}
    {trace.status === "ok" && <div className="trace-result"><span className="subtle">RoDTEP estimate</span><span className="trace-amount"><Money value={asMoney(trace.result_inr)} illustrative/></span></div>}
  </div>;
}

// Presentation-only subtraction of two API-returned 2dp amounts, done in whole paise to stay exact.
const deltaPaise = (a: number, b: number) => Math.round(a * 100) - Math.round(b * 100);

function Simulator({id, initial, baseline}: {id: number; initial: string; baseline: number | null}) {
  const [text, setText] = useState(initial);
  const [out, setOut] = useState<{trace?: IncentiveTrace; error?: string; busy: boolean}>({busy: false});
  const seq = useRef(0);
  useEffect(() => {
    const n = Number(text);
    if (text.trim() === "" || !Number.isFinite(n) || n <= 0) return;
    const mine = ++seq.current;
    const timer = setTimeout(() => {
      setOut(o => ({...o, busy: true}));
      api.simulateIncentives(id, n)
        .then(trace => { if (mine === seq.current) setOut({trace, busy: false}); })
        .catch((e: unknown) => { if (mine === seq.current) setOut({error: e instanceof Error ? e.message : "Simulation failed.", busy: false}); });
    }, 300);
    return () => clearTimeout(timer);
  }, [text, id]);
  const n = Number(text);
  const invalid = text.trim() !== "" && (!Number.isFinite(n) || n <= 0);
  const result = asMoney(out.trace?.result_inr);
  const delta = result !== null && baseline !== null ? deltaPaise(result, baseline) : null;
  return <Card>
    <div className="card-head"><h2>Correction simulator</h2><Badge tone="info">Simulation — nothing is saved.</Badge></div>
    <div className="card-body stack">
      <label className="form-field sim-input">FOB value (USD)
        <input className="input num" inputMode="decimal" value={text} onChange={e => setText(e.target.value)} aria-invalid={invalid}
          aria-describedby="sim-help"/></label>
      <p id="sim-help" className={invalid ? "error-text" : "subtle"}>{invalid ? "Enter a positive number." : "Recalculates 300 ms after you stop typing."}</p>
      {out.error && <p className="error-text" role="alert">{out.error}</p>}
      {out.trace && !invalid && <div aria-live="polite">
        {out.trace.status === "ok" ? <>
          <div className="trace-result"><span className="subtle">Simulated estimate{out.busy ? " (updating…)" : ""}</span><span className="trace-amount"><Money value={result} illustrative/></span></div>
          {out.trace.formula && <code className="formula num">{out.trace.formula}</code>}
          {delta !== null && <p className={delta === 0 ? "subtle" : delta > 0 ? "delta-up" : "delta-down"}>
            {delta === 0 ? "No change vs current" : <>{delta > 0 ? "+" : "−"}<Money value={Math.abs(delta) / 100}/> vs current <Money value={baseline}/></>}
            <small className="subtle block">Difference of two API results; the estimate itself is calculated by the server.</small></p>}
          {baseline === null && <p className="subtle">No verified current estimate to compare with. Resolve the FOB conflict first.</p>}
        </> : <p className="tone-warning card-body rounded-control">{out.trace.reason ?? "The estimate is withheld for this value."}</p>}
      </div>}
    </div>
  </Card>;
}

export function Incentives({id, goIssues}: {id: number; goIssues: () => void}) {
  const load = useCallback(() => Promise.all([api.getIncentives(id), api.listIssues(id)]), [id]);
  const state = useData(load);
  if (state.loading) return <Card><Skeleton label="Loading incentive trace"/></Card>;
  if (state.error || !state.data) return <Card><ErrorState message={state.error ?? "No data."} retry={state.reload}/></Card>;
  const [{primary, candidates}, issues] = state.data;
  // Δ is the API's own inr_impact on the open FOB / value-mismatch issue, never computed here.
  const conflict = issues.find(i => i.inr_impact !== null && (i.field_key === "fob_value" || i.field_key === "total_value")
    && ["open", "fix_suggested", "pending_approval"].includes(i.status));
  const fobInput = primary.inputs.find(i => i.field === "fob_value") ?? candidates?.[0]?.inputs.find(i => i.field === "fob_value");
  const baseline = primary.status === "ok" ? asMoney(primary.result_inr) : null;
  return <div className="stack">
    {primary.status === "ok" ? <Card><div className="card-head"><h2>RoDTEP incentive trace</h2><Badge tone="success">ok</Badge></div>
      <div className="card-body"><Trace trace={primary}/></div></Card>
    : <Card><div className="card-head"><h2>RoDTEP incentive trace</h2><Badge tone="warning">withheld</Badge></div>
      <div className="card-body stack">
        <p className="withheld"><strong>Estimate withheld.</strong> {primary.reason ?? "The inputs are not verified."}</p>
        {candidates && candidates.length > 0 && <>
          <div className="candidates">{candidates.map((c, i) => {
            const fob = c.inputs.find(x => x.field === "fob_value");
            return <div className="candidate" key={i}><Trace trace={c} title={`If FOB is ${fob?.value ?? "?"} ${fob?.currency ?? ""}${fob?.doc_type ? ` (${fob.doc_type})` : ""}`.trim()}/></div>;
          })}</div>
          {conflict && <p className="delta-row">Difference between candidates: <strong><Money value={asMoney(conflict.inr_impact)} illustrative/></strong>
            <span className="subtle"> (from the validation issue)</span></p>}
          <div><Button variant="primary" onClick={goIssues}>Resolve in Issues</Button></div>
        </>}
        {!candidates?.length && <EmptyState title="No candidate values" message="Extract the commercial invoice and confirm its HS code and FOB value."/>}
      </div></Card>}
    <Simulator id={id} initial={fobInput?.value != null ? String(fobInput.value) : ""} baseline={baseline}/>
    <p className="subtle footer-note">{FOOTER}</p>
  </div>;
}
