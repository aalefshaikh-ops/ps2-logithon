"use client";
import {useCallback, useEffect, useRef, useState, type FormEvent} from "react";
import {Paperclip, Send} from "lucide-react";
import {api, USE_MOCKS} from "@/lib/api";
import {clients} from "@/lib/mocks";
import {dateLabel} from "@/lib/format";
import {useData} from "@/lib/use-data";
import {Badge, Button, Card, EmptyState, ErrorState, Skeleton} from "@/components/ui";

async function listClients() {
  if (USE_MOCKS) return clients.map(({id,name}) => ({id,name}));
  const shipments = await api.listShipments();
  return [...new Map(shipments.map(s => [s.client_id, {id:s.client_id, name:s.client_name ?? `Client ${s.client_id}`}])).values()];
}
export default function ChatPage() {
  const people = useData(listClients);
  const [selected, setSelected] = useState<number | null>(null);
  const client = people.data?.find(p => p.id === selected) ?? people.data?.[0];
  const id = client?.id;
  const load = useCallback(() => id == null ? Promise.resolve([]) : api.getMessages(id), [id]);
  const thread = useData(load);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [waiting, setWaiting] = useState(0); // polls left while the agent answers
  const reload = thread.reload;
  useEffect(() => {
    if (waiting <= 0) return;
    const timer = setTimeout(() => { reload(); setWaiting(w => w - 1); }, 2000);
    return () => clearTimeout(timer);
  }, [waiting, reload]);
  const fileInput = useRef<HTMLInputElement>(null);
  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!id || (!text.trim() && !file)) return;
    setBusy(true); setError("");
    try { await api.simulateChat(id,text.trim(),file ?? undefined); setText(""); setFile(null); if (fileInput.current) fileInput.current.value = ""; thread.reload(); setWaiting(30); }
    catch (error) {setError(error instanceof Error ? error.message : "Could not add message.");}
    finally {setBusy(false);}
  }
  return <>
    <header className="page-head"><div><h1>Client Chat</h1><p>Review intake messages by client.</p></div>
      <Badge tone="info">Simulated channel</Badge>
    </header>
    {people.loading ? <Card><Skeleton/></Card> : people.error ? <Card><ErrorState message={people.error} retry={people.reload}/></Card>
      : !client ? <Card><EmptyState title="No clients"/></Card>
      : <div className="chat-layout"><Card className="chat-clients"><div className="card-head"><h2>Clients</h2></div>
        {people.data?.map(person => <button key={person.id} type="button" aria-pressed={id === person.id}
          onClick={() => {setSelected(person.id); setText(""); setError("");}}>{person.name}</button>)}
      </Card><Card><div className="card-head"><h2>{client.name}</h2><Button variant="quiet" onClick={thread.reload}>Refresh</Button></div>
        {thread.loading ? <Skeleton/> : thread.error ? <ErrorState message={thread.error} retry={thread.reload}/>
          : !thread.data?.length ? <EmptyState title="No messages for this client"/>
          : <ol className="thread" aria-label="Message thread">{thread.data.map(message => <li key={message.id} className={`bubble ${message.direction}`}>
            <strong className="block text-xs">{message.direction === "in" ? "Client" : "Export desk"}</strong>
            <p>{message.body ?? "Attachment"}</p><time className="num" dateTime={message.ts}>{dateLabel(message.ts)}</time>
          </li>)}</ol>}
        <form className="chat-compose" onSubmit={send}><input className="input" aria-label="Simulated incoming message"
          placeholder="Type a simulated client message…" value={text} maxLength={4000} onChange={e => setText(e.target.value)}/>
          <label className="button" title="Attach a document"><Paperclip size={17} aria-label="Attach a document"/>
            <input ref={fileInput} type="file" className="sr-only" onChange={e => setFile(e.target.files?.[0] ?? null)}/></label>
          <Button type="submit" variant="primary" disabled={busy || (!text.trim() && !file)} aria-label="Send simulated message"><Send size={17}/></Button></form>
        {(file || waiting > 0) && <p className="subtle card-body" role="status">{file ? `Attached: ${file.name}. ` : ""}{waiting > 0 ? "Waiting for the agent’s reply…" : ""}</p>}
        {error && <p role="alert" className="error-text card-body">{error}</p>}
      </Card></div>}
  </>;
}
