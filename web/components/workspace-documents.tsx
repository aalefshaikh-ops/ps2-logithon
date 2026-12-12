"use client";
import {useCallback, useEffect, useRef, useState} from "react";
import {FileText, Upload} from "lucide-react";
import {api, docTypes, USE_MOCKS, type DocType, type Document} from "@/lib/api";
import {filename} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Button, Card, docName, EmptyState, ErrorState, Skeleton, Table} from "@/components/ui";

function DocumentRow({document: doc, change, onOpen, refresh}: {
  document: Document; change: (doc:Document) => void; onOpen?: (id:number) => void; refresh: () => void;
}) {
  const {id, status} = doc;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (status !== "extracting") return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const latest = await api.getDocument(id);
        if (!active) return;
        setError("");
        change(latest);
        if (latest.status !== "extracting") return;
      } catch (error) {
        if (!active) return;
        setError(error instanceof Error ? error.message : "Could not check extraction progress.");
      }
      timer = setTimeout(poll, 2000);
    }
    timer = setTimeout(poll, 2000);
    return () => { active = false; clearTimeout(timer); };
  }, [id, status, change]);

  async function update(load: () => Promise<Document>) {
    setBusy(true); setError("");
    try { change(await load()); }
    catch (error) { setError(error instanceof Error ? error.message : "Could not update document."); }
    finally { setBusy(false); }
  }

  return <tr>
    <td data-label="Document"><div className="flex items-start gap-2"><FileText size={15} className="shrink-0 mt-0.5" aria-hidden/>
      {onOpen && status === "extracted" ? <button className="inline-link text-left" onClick={() => onOpen(id)}>{filename(doc.file_path)}</button> : filename(doc.file_path)}
    </div></td>
    <td data-label="Type"><select className="input doc-type-select" aria-label={`Document type for ${filename(doc.file_path)}`}
      value={doc.doc_type} disabled={busy || status === "extracting"}
      onChange={event => {const type = event.target.value as DocType; void update(() => api.updateDocument(id, type));}}>
      {docTypes.map(type => <option key={type} value={type}>{type.length > 5 ? docName(type) : type}</option>)}
    </select></td>
    <td data-label="Format">{doc.source_format.toUpperCase()}</td><td data-label="Channel">{doc.channel}</td><td className="num" data-label="Version">v{doc.version}</td>
    <td data-label="Status"><Badge tone={status === "extracted" ? "success" : status === "failed" ? "danger" : status === "extracting" ? "info" : "neutral"}>{status}</Badge>
      {(doc.error || doc.progress) && <div className={`mt-1 text-xs ${doc.error ? "error-text" : "subtle"}`}>{doc.error ?? doc.progress}</div>}
      {status === "failed" && <Button variant="quiet" disabled={busy} onClick={() => void update(async () => (await api.extractDocument(id)).document)}>Retry extraction</Button>}
      {doc.held && <div className="hold-box" role="group" aria-label="Possible wrong shipment">
        <Badge tone="warning">Possible wrong shipment</Badge>
        <ul className="hold-reasons">{doc.hold?.reasons.slice(0, 4).map(reason => <li key={reason}>{reason}</li>)}</ul>
        {doc.hold?.likely_match && <p className="subtle text-xs">Likely match: <strong>{doc.hold.likely_match.ref}</strong>
          {doc.hold.likely_match.same_client ? " (same client)" : ` — belongs to ${doc.hold.likely_match.client_name ?? "another client"}. Contact both clients; it cannot be moved here.`}</p>}
        <div className="actions">
          <Button disabled={busy} onClick={() => void update(() => api.useDocumentAnyway(id, "Export desk"))}>Use anyway</Button>
          {doc.hold?.likely_match?.same_client && <Button disabled={busy} onClick={() => {
            setBusy(true); setError("");
            api.moveDocumentToMatch(id, "Export desk").then(refresh, e => setError(e instanceof Error ? e.message : "Could not move document."))
              .finally(() => setBusy(false));
          }}>Move to {doc.hold.likely_match.ref}</Button>}
        </div>
      </div>}
      {error && <p role="alert" className="error-text text-xs">{error}</p>}
    </td>
  </tr>;
}

export function Documents({id, onOpen, onChanged}: {id:number; onOpen?: (id:number) => void; onChanged?: () => void}) {
  const load = useCallback(() => api.listDocuments(id), [id]);
  const state = useData(load);
  const ref = useRef<HTMLInputElement>(null);
  const [updates, setUpdates] = useState<Record<number,Document>>({});
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const feedbackInfo = /already uploaded/i.test(feedback);
  const [error, setError] = useState("");
  const change = useCallback((doc:Document) => { setUpdates(old => ({...old, [doc.id]:doc})); onChanged?.(); }, [onChanged]);
  const docs = state.data?.map(doc => updates[doc.id] ?? doc);
  function refresh() { setUpdates({}); state.reload(); onChanged?.(); }
  async function run(action: () => Promise<string>) {
    setBusy(true); setError(""); setFeedback("");
    try { setFeedback(await action()); }
    catch (error) { setError(error instanceof Error ? error.message : "Document request failed."); }
    finally { refresh(); setBusy(false); }
  }
  async function upload(files: FileList | null) {
    if (!files?.length || busy) return;
    const selected = Array.from(files);
    const unsupported = selected.find(file => !/\.(pdf|png|jpe?g|xlsx|csv|eml)$/i.test(file.name));
    if (unsupported) { setError(`Unsupported file type for ${unsupported.name}.`); return; }
    await run(async () => {
      const notices: string[] = [];
      for (const file of selected) {
        const result = await api.uploadDocument(id, file);
        if (result.duplicate) notices.push(result.message ?? `${file.name} was already uploaded as ${result.document.doc_type} v${result.document.version}.`);
      }
      if (notices.length) return notices.join(" ");
      return USE_MOCKS ? "Added to this mock shipment." : "Upload complete.";
    });
    if (ref.current) ref.current.value = "";
  }
  return <div className="stack">
    <div className="dropzone" data-drag={dragging} onDragOver={e => {e.preventDefault(); setDragging(true);}}
      onDragLeave={() => setDragging(false)} onDrop={e => {e.preventDefault(); setDragging(false); void upload(e.dataTransfer.files);}}>
      <Upload size={25} aria-hidden/><div><h2>Upload documents</h2><p className="subtle">Drop PDF, scan, Excel, CSV or email files here.</p></div>
      <div className="actions"><Button onClick={() => ref.current?.click()} disabled={busy}>{busy ? "Working…" : "Choose files"}</Button></div>
      <input ref={ref} aria-label="Upload document files" type="file" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.xlsx,.csv,.eml" onChange={e => void upload(e.target.files)}/>
    </div>
    {feedback && <p role="status" className={feedbackInfo ? "notice-info" : "subtle"}>{feedback}</p>}{error && <p role="alert" className="error-text">{error}</p>}
    <Card tilt>
      <div className="card-head"><h2>Shipment documents</h2><div className="actions">
        <Button disabled={busy || !docs?.some(d => d.status === "uploaded")} onClick={() => void run(async () => {
          const result = await api.extractAll(id);
          return result.queued_document_ids.length ? `Queued ${result.queued_document_ids.length} documents.` : "No documents queued.";
        })}>Extract all</Button>
        <Button variant="quiet" disabled={busy} onClick={refresh}>Refresh</Button>
      </div></div>
      {state.loading ? <Skeleton/> : state.error ? <ErrorState message={state.error} retry={refresh}/>
        : !docs?.length ? <EmptyState title="No documents uploaded" message="Add documents to populate the comparison."/>
        : <Table label="Shipment document list" wide="tight-table cards-sm"><thead><tr>{["Document","Type","Format","Channel","Version","Status"].map(h => <th scope="col" key={h}>{h}</th>)}</tr></thead>
          <tbody>{docs.map(doc => <DocumentRow key={doc.id} document={doc} change={change} onOpen={onOpen} refresh={refresh}/>)}</tbody></Table>}
    </Card>
  </div>;
}
