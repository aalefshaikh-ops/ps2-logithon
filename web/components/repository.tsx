"use client";
import {useCallback, useState, type FormEvent} from "react";
import Link from "next/link";
import {Archive, FileText, Search} from "lucide-react";
import {api, docTypes, type DocType, type SearchParams} from "@/lib/api";
import {dateLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Button, Card, DocTypeChip, EmptyState, ErrorState, Skeleton} from "@/components/ui";

function Snippet({text}: {text:string}) {
  return <span>{text.split(/(<mark>[\s\S]*?<\/mark>)/gi).map((part,i) => {
    const marked = /^<mark>/i.test(part);
    const safe = (marked ? part.slice(6,-7) : part).replace(/&(amp|lt|gt|quot|#x27);/g, (_,name:string) =>
      ({amp:"&",lt:"<",gt:">",quot:'"', "#x27":"'"}[name] ?? ""));
    return marked ? <mark key={i}>{safe}</mark> : safe;
  })}</span>;
}
export function Repository({initialQuery}: {initialQuery:string}) {
  const [filters, setFilters] = useState<SearchParams>({q:initialQuery});
  const load = useCallback(() => Promise.all([api.search(filters),api.listShipments()]), [filters]);
  const state = useData(load);
  const results = state.data?.[0];
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    setFilters({q: String(f.get("q")).trim(), buyer: String(f.get("buyer")).trim(), hs: String(f.get("hs")).trim(),
      doc_type: String(f.get("doc_type")) as DocType | ""});
  }
  return <>
    <header className="page-head"><div><h1>Repository</h1><p>Find shipment records and source documents.</p></div></header>
    <div className="stack">
      <Card className="card-body"><form className="search-filters" onSubmit={submit}>
        <label className="form-field">Search<input className="input" name="q" defaultValue={initialQuery} placeholder="Reference or document" maxLength={300}/></label>
        <label className="form-field">Buyer<input className="input" name="buyer" placeholder="Any buyer" maxLength={200}/></label>
        <label className="form-field">HS code<input className="input" name="hs" inputMode="numeric" pattern="[0-9]{0,8}" maxLength={8} placeholder="Any code"/></label>
        <label className="form-field">Document type<select className="input" name="doc_type"><option value="">All types</option>{docTypes.map(t => <option key={t}>{t}</option>)}</select></label>
        <Button variant="primary" type="submit"><Search size={14} aria-hidden/> Search</Button>
      </form></Card>
      <Card><div className="card-head"><h2>Results</h2>{results && <span className="subtle num">{results.length} found</span>}</div>
        {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
          : !results?.length ? <EmptyState title="No results" message="Try a different reference, buyer or document type."/>
          : <ul className="result-list">{results.map(r => {
            const shipment = state.data?.[1].find(s => s.ref === r.shipment_ref);
            const Icon = r.type === "document" ? FileText : Archive;
            return <li key={`${r.type}-${r.document_id ?? r.shipment_ref}`}>
              <Icon className="result-icon" size={17} aria-hidden/>
              <div className="min-w-0">
                {shipment ? <Link className="inline-link" href={`/shipments/${shipment.id}`}>{r.shipment_ref}</Link> : <strong>{r.shipment_ref}</strong>}
                <p><Snippet text={r.snippet}/></p>
              </div>
              <div className="actions result-meta">{r.doc_type ? <DocTypeChip type={r.doc_type}/> : <Badge>Shipment</Badge>}
                {r.version !== null && <span className="subtle num">v{r.version}</span>}<time className="subtle num" dateTime={r.created_at}>{dateLabel(r.created_at)}</time></div>
            </li>;
          })}</ul>}
      </Card>
    </div>
  </>;
}
