"use client";
import {useCallback, useEffect, useState} from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import {Archive, FileText} from "lucide-react";
import {api, docTypes, type DocType, type SearchParams, type SearchResult} from "@/lib/api";
import {dateLabel, fieldLabel, filename} from "@/lib/format";
import {useData, useLiveData} from "@/lib/use-data";
import {motion} from "motion/react";
import {Badge, Button, Card, DocTypeChip, Drawer, EmptyState, ErrorState, Skeleton, useMotionDisabled} from "@/components/ui";

const PdfSource = dynamic(() => import("./pdf-source"), {ssr: false, loading: () => <Skeleton label="Loading PDF viewer"/>});

/** Renders only <mark> from the API's escaped HTML; everything else becomes plain text nodes. */
function Snippet({text}: {text: string}) {
  return <span>{text.split(/(<mark>[\s\S]*?<\/mark>)/gi).map((part, i) => {
    const marked = /^<mark>/i.test(part);
    const safe = (marked ? part.slice(6, -7) : part).replace(/&(amp|lt|gt|quot|#x27|#39);/g, (_, name: string) =>
      ({amp: "&", lt: "<", gt: ">", quot: '"', "#x27": "'", "#39": "'"}[name] ?? ""));
    return marked ? <mark key={i}>{safe}</mark> : safe;
  })}</span>;
}

function DocumentView({documentId}: {documentId: number}) {
  const state = useData(useCallback(() => Promise.all([api.getDocument(documentId), api.getDocumentVersions(documentId), api.getDocumentPages(documentId)]), [documentId]));
  if (state.loading) return <Skeleton label="Loading document"/>;
  if (state.error || !state.data) return <ErrorState message={state.error ?? "No data."} retry={state.reload}/>;
  const [doc, versions, pages] = state.data;
  const url = api.documentFileUrl(documentId);
  return <div className="stack">
    <div className="actions"><DocTypeChip type={doc.doc_type}/><span className="num">v{doc.version}</span><span className="subtle">{filename(doc.file_path)}</span></div>
    <Link className="inline-link" href={`/shipments/${doc.shipment_id}?document=${documentId}`}>Open extracted fields in the shipment</Link>
    {doc.source_format === "pdf" ? <PdfSource url={url} pages={pages} box={null}/>
      : doc.source_format === "image" ? <div className="pdf-scroll">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img className="source-image" src={url} alt={`${doc.doc_type} scan`}/></div>
      : <p className="subtle">No visual preview for spreadsheets and emails. Open the fields view to see the extracted values and cell references.</p>}
    <section><h3 className="trace-title">Version history</h3>
      {versions.length <= 1 ? <p className="subtle">This is the only version of this document.</p>
      : <ol className="version-chain">{versions.map(v => <li key={v.document_id} aria-current={v.document_id === documentId ? "true" : undefined}>
        <div className="actions"><strong>v{v.version}</strong><span className="subtle">{filename(v.filename)}</span><span className="subtle num">{dateLabel(v.created_at)}</span>
          {v.supersedes_id !== null && <Badge>replaces v{versions.find(x => x.document_id === v.supersedes_id)?.version ?? "?"}</Badge>}</div>
        {v.changed_fields.length > 0 ? <ul className="changes">{v.changed_fields.map(c => <li key={c.field_key}>
          <span className="subtle">{fieldLabel(c.field_key)}</span> <span className="num">{c.before ?? "—"}</span> → <strong className="num">{c.after ?? "—"}</strong></li>)}</ul>
          : v.supersedes_id !== null && <p className="subtle">No extracted field values changed.</p>}
      </li>)}</ol>}
    </section>
  </div>;
}

export function Repository({initialQuery}: {initialQuery: string}) {
  const [form, setForm] = useState({q: initialQuery, buyer: "", hs: "", doc_type: "" as DocType | ""});
  const [filters, setFilters] = useState<SearchParams>({q: initialQuery});
  const [opened, setOpened] = useState<number | null>(null);
  useEffect(() => {
    const t = setTimeout(() => setFilters({q: form.q.trim(), buyer: form.buyer.trim(), hs: form.hs.trim(), doc_type: form.doc_type}), 300);
    return () => clearTimeout(t);
  }, [form]);
  const load = useCallback(() => Promise.all([api.search(filters), api.listShipments()]), [filters]);
  const state = useLiveData(load, 600000); // keeps the previous results visible while a new search loads
  const reduced = useMotionDisabled();
  const results: SearchResult[] | undefined = state.data?.[0];
  const resultsKey = results ? results.map(r => `${r.type}:${r.document_id ?? r.shipment_ref}:${r.snippet.length}`).join("|") : "";
  const set = (k: keyof typeof form) => (e: {target: {value: string}}) => setForm(f => ({...f, [k]: e.target.value}));
  return <>
    <header className="page-head"><div><h1>Repository</h1><p>Find shipment records and source documents.</p></div></header>
    <div className="stack">
      <Card className="card-body"><form className="search-filters" role="search" onSubmit={e => e.preventDefault()}>
        <label className="form-field">Search<input className="input" value={form.q} onChange={set("q")} placeholder="Reference, buyer or document text" maxLength={300}/></label>
        <label className="form-field">Buyer<input className="input" value={form.buyer} onChange={set("buyer")} placeholder="Any buyer" maxLength={200}/></label>
        <label className="form-field">HS code<input className="input num" value={form.hs} onChange={e => setForm(f => ({...f, hs: e.target.value.replace(/\D/g, "").slice(0, 8)}))} inputMode="numeric" placeholder="Any code"/></label>
        <label className="form-field">Document type<select className="input" value={form.doc_type} onChange={set("doc_type")}><option value="">All types</option>{docTypes.map(t => <option key={t}>{t}</option>)}</select></label>
      </form></Card>
      <Card><div className="card-head"><h2>Results</h2>{results && <span className="subtle num">{results.length} found</span>}</div>
        {state.loading ? <Skeleton/> : state.error && !results ? <ErrorState message={state.error} retry={state.reload}/>
          : !results?.length ? <EmptyState title="No results" message="Try a different reference, buyer or document type."/>
          : <motion.ul key={resultsKey} className="result-list"
            initial={reduced ? false : { opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={reduced ? { duration: 0 } : { duration: 0.15, ease: "easeOut" }}>{results.map(r => {
            const shipment = state.data?.[1].find(s => s.ref === r.shipment_ref);
            const Icon = r.type === "document" ? FileText : Archive;
            return <li key={`${r.type}-${r.document_id ?? r.shipment_ref}`}>
              <Icon className="result-icon" size={17} aria-hidden/>
              <div className="min-w-0">
                {shipment ? <Link className="inline-link" href={`/shipments/${shipment.id}`}>{r.shipment_ref}</Link> : <strong>{r.shipment_ref}</strong>}
                <p className="snippet"><Snippet text={r.snippet}/></p>
                {r.document_id !== null && <Button variant="quiet" onClick={() => setOpened(r.document_id)}>Preview and versions</Button>}
              </div>
              <div className="actions result-meta">{r.doc_type ? <DocTypeChip type={r.doc_type}/> : <Badge>Shipment</Badge>}
                {r.version !== null && <span className="subtle num">v{r.version}</span>}<time className="subtle num" dateTime={r.created_at}>{dateLabel(r.created_at)}</time></div>
            </li>;
          })}</motion.ul>}
      </Card>
    </div>
    <Drawer open={opened !== null} onClose={() => setOpened(null)} title="Document" wide>{opened !== null && <DocumentView documentId={opened}/>}</Drawer>
  </>;
}
