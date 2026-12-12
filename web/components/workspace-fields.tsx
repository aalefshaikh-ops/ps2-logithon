"use client";
import dynamic from "next/dynamic";
import {useToast} from "@/components/toast";
import {FileText, Image as ImageIcon, Mail, Table2} from "lucide-react";
import {useCallback, useState, type FormEvent} from "react";
import {api, USE_MOCKS, type Document, type ExtractedField} from "@/lib/api";
import {fieldLabel, filename} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Button, Card, ConfidenceBar, EmptyState, ErrorState, Skeleton} from "@/components/ui";

const PdfSource = dynamic(() => import("./pdf-source"), {ssr:false, loading:() => <Skeleton label="Loading PDF viewer"/>});
export type FieldTarget = {documentId:number; fieldId?:number};

function PdfPreview({doc, field}: {doc:Document; field?:ExtractedField}) {
  const load = useCallback(() => api.getDocumentPages(doc.id), [doc.id]);
  const state = useData(load);
  if (state.loading) return <Skeleton label="Loading source pages"/>;
  if (state.error) return <ErrorState message={state.error} retry={state.reload}/>;
  return <PdfSource url={api.documentFileUrl(doc.id)} pages={state.data ?? []} box={field?.bbox_json ?? null}/>;
}

function SourceViewer({doc, field, fields}: {doc:Document; field?:ExtractedField; fields:ExtractedField[]}) {
  const [imageError, setImageError] = useState(false);
  const image = doc.source_format === "image";
  const pdf = doc.source_format === "pdf";
  const browserFile = (image || pdf) && !USE_MOCKS;
  const snippets = [...new Set(fields.map(f => f.source_snippet).filter((s): s is string => Boolean(s)))];
  return <Card tilt>
    <div className="card-head"><h2>Document source</h2>{!USE_MOCKS && <a className="inline-link text-xs" href={api.documentFileUrl(doc.id)} target="_blank" rel="noreferrer">Open original</a>}</div>
    {browserFile && pdf ? <PdfPreview doc={doc} field={field}/>
      : browserFile && image && !imageError
        // The API serves the original scan at runtime without a Next image proxy.
        // eslint-disable-next-line @next/next/no-img-element
        ? <img className="source-image" src={api.documentFileUrl(doc.id)} alt={filename(doc.file_path)} onError={() => setImageError(true)}/>
        : browserFile && imageError ? <ErrorState message="The source image could not be loaded." retry={() => setImageError(false)}/>
          : <div className="card-body"><h3 className="font-semibold">Extracted source snippets</h3>
            {!snippets.length ? <p className="subtle">No source text is available for this document.</p>
              : <ul className="source-snippets">{snippets.map(snippet => <li key={snippet}>{snippet}</li>)}</ul>}
          </div>}
    {field && (!field.bbox_json || !browserFile) && <div className="source-found card-body"><strong>Found in:</strong>
      <p>{field.source_snippet ?? "No source snippet was supplied."}</p>
    </div>}
  </Card>;
}

const basisLabels = {corroborated: "Corroborated", snippet: "Seen in snippet", unverified: "Unverified"} as const;
const sourceIcons = {pdf_text:FileText, vision:ImageIcon, cell:Table2, email_text:Mail};
const sourceLabels = {pdf_text:"PDF text", vision:"Image source", cell:"Spreadsheet cell", email_text:"Email text"};

function DocumentFields({doc, target, select}: {doc:Document; target?:number; select:(id:number)=>void}) {
  const load = useCallback(() => api.getFields(doc.id), [doc.id]);
  const state = useData(load);
  const [editing, setEditing] = useState<number | null>(null);
  const toast = useToast();
  const [busy, setBusy] = useState<number | null>(null);
  const [saved, setSaved] = useState<ExtractedField | null>(null);
  const [error, setError] = useState("");
  const fields = (state.data ?? []).map(field => field.id === saved?.id ? saved : field);
  const selected = fields.find(field => field.id === target);
  async function confirm(field:ExtractedField, value?:string) {
    setBusy(field.id); setError("");
    try {
      setSaved(await api.confirmField(field.id, value));
      toast(value === undefined ? "Field confirmed." : "Field updated and confirmed.");
      setEditing(null);
      state.reload();
    } catch (error) {setError(error instanceof Error ? error.message : "Could not save the field."); toast("Could not save the field.", "danger");}
    finally {setBusy(null);}
  }
  function edit(event:FormEvent<HTMLFormElement>, field:ExtractedField) {
    event.preventDefault();
    const value = String(new FormData(event.currentTarget).get("value")).trim();
    if (!value) {setError("Enter a value before saving."); return;}
    void confirm(field, value);
  }
  return <div className="field-workspace">
    <SourceViewer doc={doc} fields={fields} field={selected}/>
    <Card tilt><div className="card-head"><h2>Extracted fields</h2>{state.data && <span className="subtle num">{fields.length} fields</span>}</div>
      {error && <p role="alert" className="error-text px-3 pt-2">{error}</p>}
      {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={state.reload}/>
        : !fields.length ? <EmptyState title="No extracted fields"/>
        : <ul className="field-list">{fields.map(field => {
          const Icon = field.source_kind ? sourceIcons[field.source_kind] : FileText;
          const detail = field.confidence_detail;
          const basis = detail?.evidence_basis ? basisLabels[detail.evidence_basis] : null;
          const breakdown = detail ? `Evidence ${detail.evidence} · Format ${detail.format} · Consistency ${detail.consistency} · Model ${detail.model}` : "Confidence breakdown unavailable";
          return <li key={field.id} data-selected={field.id === target}>
            <button type="button" className="field-pick" aria-pressed={field.id === target} onClick={() => select(field.id)}>
              <span className="actions"><Icon size={14} aria-hidden/>
                <span className="sr-only">{field.source_kind ? sourceLabels[field.source_kind] : "Source unavailable"}</span>
                <strong>{fieldLabel(field.field_key)}</strong>
                {field.needs_confirmation && <Badge tone="warning">Check</Badge>}
                {field.verified_by && <Badge tone="success">Confirmed</Badge>}
              </span>
              <span className="num field-value">{field.normalized ?? field.raw ?? "—"}</span>
            </button>
            <div className="field-confidence" tabIndex={0} title={breakdown} aria-label={breakdown}><ConfidenceBar value={field.confidence}/>{basis && <span className="subtle">{basis}</span>}</div>
            {editing === field.id ? <form className="actions field-actions" onSubmit={event => edit(event, field)}>
              <input className="input" aria-label={`Edit ${fieldLabel(field.field_key)}`} name="value" defaultValue={field.normalized ?? field.raw ?? ""} required/>
              <Button variant="primary" type="submit" disabled={busy !== null}>Save</Button>
              <Button variant="quiet" onClick={() => setEditing(null)} disabled={busy !== null}>Cancel</Button>
            </form> : <div className="actions field-actions">
              <Button variant="quiet" disabled={busy !== null || !!field.verified_by || field.normalized === null} onClick={() => {select(field.id); void confirm(field);}}>Confirm</Button>
              <Button variant="quiet" disabled={busy !== null} onClick={() => {select(field.id); setEditing(field.id); setError("");}}>Edit value</Button>
            </div>}
          </li>;
        })}</ul>}
    </Card>
  </div>;
}

export function Fields({id, target, select}: {id:number; target:FieldTarget | null; select:(target:FieldTarget)=>void}) {
  const load = useCallback(() => api.listDocuments(id), [id]);
  const state = useData(load);
  const docs = state.data?.filter(doc => doc.status === "extracted") ?? [];
  const doc = docs.find(d => d.id === target?.documentId)
    ?? docs.find(d => d.doc_type === "CI" && d.source_format === "pdf")
    ?? docs[0];
  if (state.loading) return <Card><Skeleton label="Loading documents"/></Card>;
  if (state.error) return <Card><ErrorState message={state.error} retry={state.reload}/></Card>;
  if (!doc) return <Card><EmptyState title="No extracted documents" message="Extract a document to inspect its fields."/></Card>;
  return <div className="stack">
    <label className="form-field field-doc-picker">Document
      <select className="input" value={doc.id} onChange={event => select({documentId:Number(event.target.value)})}>
        {docs.map(d => <option value={d.id} key={d.id}>{d.doc_type} · {filename(d.file_path)} (v{d.version})</option>)}
      </select>
    </label>
    <DocumentFields key={doc.id} doc={doc} target={target?.documentId === doc.id ? target.fieldId : undefined}
      select={fieldId => select({documentId:doc.id,fieldId})}/>
  </div>;
}
