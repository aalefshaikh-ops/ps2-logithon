"use client";
import {useState, type FormEvent} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {Plus} from "lucide-react";
import {api, USE_MOCKS} from "@/lib/api";
import {clients} from "@/lib/mocks";
import {deadlineLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Button, Card, Drawer, EmptyState, ErrorState, PriorityChip, Skeleton, Table} from "@/components/ui";

export default function ShipmentsPage() {
  const state = useData(api.listShipments);
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const ref = String(data.get("ref")).trim();
    if (!ref) { setError("Enter a shipment reference."); return; }
    setBusy(true); setError("");
    try {
      const item = await api.createShipment({ref, client_id: Number(data.get("client_id")), cargo_type: String(data.get("cargo_type")),
        product: String(data.get("product")).trim() || null, dest_port: String(data.get("dest_port")).trim() || null});
      setOpen(false); state.reload(); router.push(`/shipments/${item.id}`);
    } catch (error) {
      setError(error instanceof Error ? error.message : "Could not create shipment.");
    } finally { setBusy(false); }
  }
  return <>
    <header className="page-head"><div><h1>Shipments</h1><p>Open shipment records and review their documentation.</p></div>
      <Button variant="primary" onClick={() => {setError(""); setOpen(true);}}><Plus size={16} aria-hidden/> New shipment</Button>
    </header>
    <Card tilt>{state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
      : !state.data?.length ? <EmptyState title="No shipments" message="Create a shipment to start collecting documents."/>
      : <Table label="Shipment records" wide="tight-table cards-sm"><thead><tr>{["Reference","Client","Cargo","Destination","Priority","Deadline (IST)","Status"].map(h => <th scope="col" key={h}>{h}</th>)}</tr></thead>
        <tbody>{state.data.map(s => <tr key={s.id}><td data-label="Reference"><Link className="inline-link" href={`/shipments/${s.id}`}>{s.ref}</Link></td>
          <td data-label="Client">{s.client_name ?? `Client ${s.client_id}`}</td><td data-label="Cargo">{s.cargo_type}</td><td data-label="Destination">{s.dest_port ?? s.dest_country ?? "—"}</td>
          <td data-label="Priority"><PriorityChip level={s.priority_level}/></td>
          <td className="num" data-label="Deadline">{deadlineLabel(s.filing_deadline)}</td>
          <td data-label="Status"><Badge>{s.status.replaceAll("_"," ")}</Badge></td></tr>)}</tbody></Table>}
    </Card>
    <Drawer open={open} onClose={() => setOpen(false)} title="New shipment">
      <form onSubmit={submit} className="stack">
        <label className="form-field">Shipment reference<input className="input" name="ref" required maxLength={80} placeholder="SHP-0152"/></label>
        <label className="form-field">Client{USE_MOCKS ? <select className="input" name="client_id">{clients.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          : <input className="input" name="client_id" type="number" min={1} required/>}</label>
        <label className="form-field">Cargo type<select className="input" name="cargo_type"><option value="general">General</option><option value="pharma">Pharma</option><option value="chemicals">Chemicals</option><option value="food">Food</option></select></label>
        <label className="form-field">Product<input className="input" name="product" maxLength={200}/></label>
        <label className="form-field">Destination port<input className="input" name="dest_port" maxLength={100}/></label>
        {error && <p role="alert" className="error-text">{error}</p>}
        <div className="actions"><Button variant="primary" type="submit" disabled={busy}>{busy ? "Creating…" : "Create shipment"}</Button>
          <Button onClick={() => setOpen(false)}>Cancel</Button></div>
      </form>
    </Drawer>
  </>;
}
