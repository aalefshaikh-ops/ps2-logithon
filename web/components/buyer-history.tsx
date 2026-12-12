"use client";
import {useCallback, useState} from "react";
import {History, Info} from "lucide-react";
import {api} from "@/lib/api";
import {dateLabel, fieldLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Button, EmptyState, ErrorState, Skeleton, Table} from "@/components/ui";

function Body({id}: {id: number}) {
  const state = useData(useCallback(() => api.getReference(id), [id]));
  if (state.loading) return <Skeleton label="Loading buyer history"/>;
  if (state.error || !state.data) return <ErrorState message={state.error ?? "No data."} retry={state.reload}/>;
  const ref = state.data;
  if (!ref.shipments.length) return <EmptyState title="No past shipments" message={ref.buyer_name ? `No earlier shipments for ${ref.buyer_name}.` : "The buyer is not known yet."}/>;
  const flag = (key: string, value: string | null) => ref.flags.find(f => f.field_key === key && value !== null && value !== f.current_value);
  const cell = (key: string, value: string | null) => {
    const f = flag(key, value);
    return <td className="num">{value ?? "—"}{f && <span className="info-flag" title={`This shipment uses ${f.current_value}; the usual value is ${f.typical_value}.`}> <Info size={13} aria-label="Differs from this shipment"/></span>}</td>;
  };
  return <>
    <p><strong>{ref.buyer_name}</strong> · {ref.shipments.length} earlier shipments</p>
    {ref.flags.length > 0 && <ul className="subtle">{ref.flags.map(f => <li key={f.field_key}><Info size={13} className="inline" aria-hidden/> {fieldLabel(f.field_key)}: this shipment <span className="num">{f.current_value}</span>, usual <span className="num">{f.typical_value}</span> (info only)</li>)}</ul>}
    <Table label="Buyer's past shipments" wide="tight-table"><thead><tr>{["Shipment", "Date", "HS code", "Unit price", "Currency", "Incoterm"].map(h => <th scope="col" key={h}>{h}</th>)}</tr></thead>
      <tbody>{ref.shipments.map(s => <tr key={s.shipment_ref}><td>{s.shipment_ref}</td><td className="num">{dateLabel(s.created_at)}</td>
        {cell("hs_code", s.hs_code)}{cell("unit_price", s.unit_price)}{cell("currency", s.currency)}{cell("incoterm", s.incoterm)}</tr>)}</tbody></Table>
  </>;
}

export function BuyerHistory({id}: {id: number}) {
  const [open, setOpen] = useState(false);
  return <div className="popover-wrap" onKeyDown={e => { if (e.key === "Escape") setOpen(false); }}>
    <Button aria-expanded={open} aria-controls="buyer-history" onClick={() => setOpen(o => !o)}><History size={14} aria-hidden/> Buyer history</Button>
    {open && <div id="buyer-history" className="popover" role="region" aria-label="Buyer history">{<Body id={id}/>}</div>}
  </div>;
}
