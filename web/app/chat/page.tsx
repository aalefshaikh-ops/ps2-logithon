"use client";

import {useCallback, useRef, useState, type FormEvent} from "react";
import {Paperclip, Send} from "lucide-react";
import {api, API_BASE, USE_MOCKS, type Message} from "@/lib/api";
import {clients} from "@/lib/mocks";
import {dateLabel} from "@/lib/format";
import {useData, useLiveData} from "@/lib/use-data";
import {Badge, Button, Card, EmptyState, ErrorState, Skeleton} from "@/components/ui";

async function listClients() {
  if (USE_MOCKS) return clients.map(({id, name}) => ({id, name}));
  const shipments = await api.listShipments();
  return [...new Map(shipments.map(s => [s.client_id, {
    id: s.client_id, name: s.client_name ?? `Client ${s.client_id}`,
  }])).values()];
}

function deliveryLabel(message: Message) {
  switch (message.delivery_status) {
    case "queued": return "Queued";
    case "sent": return "Sent";
    case "delivered": return "Delivered";
    case "read": return "Read";
    case "failed":
      if (message.delivery_error_code === 131031) return "Not delivered: Meta account pending verification (131031)";
      return message.delivery_error_code ? `Not delivered (${message.delivery_error_code})` : "Not delivered";
    default: return "Delivery unconfirmed";
  }
}

function Conversation({id, name}: {id: number; name: string}) {
  const load = useCallback(() => api.getMessages(id), [id]);
  // Fetch the full thread so receipts can update messages already on screen.
  const thread = useLiveData(load, 5000);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || (!text.trim() && !file)) return;
    setBusy(true);
    setError("");
    try {
      await api.simulateChat(id, text.trim(), file ?? undefined);
      setText("");
      setFile(null);
      if (fileInput.current) fileInput.current.value = "";
      thread.reload();
    } catch (error) {
      setError(error instanceof Error ? error.message : "Could not add message.");
    } finally {
      setBusy(false);
    }
  }

  return <Card>
    <div className="card-head"><h2>{name}</h2><Button variant="quiet" onClick={thread.reload}>Refresh</Button></div>
    {thread.error && <ErrorState message={thread.error} retry={thread.reload}/>}
    {thread.loading ? <Skeleton/> : !thread.data?.length
      ? !thread.error && <EmptyState title="No messages for this client"/>
      : <ol className="thread" aria-label="Message thread">{thread.data.map(message => <li key={message.id} className={`bubble ${message.direction}`}>
        <div className="chat-message-heading">
          <strong className="text-xs">{message.direction === "in" ? "Client" : "Export desk"}</strong>
          <Badge tone={message.channel === "whatsapp" ? "success" : "neutral"}>{message.channel === "whatsapp" ? "WhatsApp" : "Simulator"}</Badge>
        </div>
        <p>{(message.body ?? "Attachment").split(/(\/shipments\/\d+\/report\.txt)/).map((part, i) =>
          i % 2 ? <a key={i} className="inline-link" href={`${API_BASE}${part}`} download>Download report</a> : part)}</p>
        <time className="num" dateTime={message.ts}>{dateLabel(message.ts)}</time>
        {message.channel === "whatsapp" && message.direction === "out" &&
          <p className={`chat-delivery ${message.delivery_status === "failed" ? "error-text" : "subtle"}`}>
            {deliveryLabel(message)}
          </p>}
      </li>)}</ol>}
    <form className="chat-compose" onSubmit={send}>
      <label className="chat-compose-text">
        <span>Simulate a client message</span>
        <input className="input" placeholder="Type a message…" value={text} maxLength={4000} onChange={e => setText(e.target.value)}/>
      </label>
      <label className="button" title="Attach a document"><Paperclip size={17} aria-hidden="true"/>
        <input ref={fileInput} type="file" className="sr-only" aria-label="Attach a document" onChange={e => setFile(e.target.files?.[0] ?? null)}/>
      </label>
      <Button type="submit" variant="primary" disabled={busy || (!text.trim() && !file)} aria-label="Send simulated message"><Send size={17}/></Button>
    </form>
    {file && <p className="subtle card-body" role="status">Attached: {file.name}</p>}
    {error && <p role="alert" className="error-text card-body">{error}</p>}
  </Card>;
}

export default function ChatPage() {
  const people = useData(listClients);
  const config = useData(api.getConfig);
  const [selected, setSelected] = useState<number | null>(null);
  const client = people.data?.find(person => person.id === selected) ?? people.data?.[0];
  const live = config.data?.whatsapp_mode === "live";
  const liveLabel = config.data?.whatsapp_provider === "twilio" ? "WhatsApp live (Twilio sandbox)" : "WhatsApp live";
  return <>
    <header className="page-head"><div><h1>Client Chat</h1><p>Review intake messages by client.</p></div>
      {config.data && <Badge tone={live ? "success" : "info"}>{live ? liveLabel : "Simulated channel"}</Badge>}
    </header>
    {config.error && <ErrorState message={config.error} retry={config.reload}/>}
    {people.loading ? <Card><Skeleton/></Card> : people.error ? <Card><ErrorState message={people.error} retry={people.reload}/></Card>
      : !client ? <Card><EmptyState title="No clients"/></Card>
      : <div className="chat-layout"><Card className="chat-clients"><div className="card-head"><h2>Clients</h2></div>
        {people.data?.map(person => <button key={person.id} type="button" aria-pressed={client.id === person.id}
          onClick={() => setSelected(person.id)}>{person.name}</button>)}
      </Card><Conversation key={client.id} id={client.id} name={client.name}/></div>}
  </>;
}
