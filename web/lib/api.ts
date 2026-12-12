import * as mock from "./mocks";
import type { ApiConfig, PriorityHistoryEntry, Approval, ApprovalStatus, CargoRequirement, CompareMatrix, Document, DocumentPage, DocumentVersion, DocType, ExtractedField, IncentiveResult, IncentiveTrace, Issue, IssueStatus, Message, Notification, QueueItem, QueueResponse, Readiness, Reference, RuleVersion, SearchParams, SearchResult, Shipment, ShipmentDetail, ShipmentField, ShipmentInput, ShipmentSummary, TimelineEntry } from "./types";

export * from "./types";
export const API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
export const USE_MOCKS = process.env.NEXT_PUBLIC_USE_MOCKS === "true" ||
  (process.env.NEXT_PUBLIC_USE_MOCKS === undefined && process.env.NODE_ENV === "development");

export class ApiError extends Error {
  constructor(message: string, public status: number, public detail?: unknown) { super(message); this.name = "ApiError"; }
}

type ModelNotice = "offline" | "cached" | null;
let modelNotice: ModelNotice = null;
let modelNoticeRequest: string | null = null;
const modelListeners = new Set<() => void>();
const cachedReads = new Map<string, unknown>();

export function subscribeModelNotice(listener: () => void) {
  modelListeners.add(listener);
  return () => { modelListeners.delete(listener); };
}
export const getModelNotice = () => modelNotice;
export const getServerModelNotice = (): ModelNotice => null;

function notifyModel(notice: ModelNotice, key: string | null = null) {
  if (typeof window === "undefined") return;
  modelNoticeRequest = key;
  if (modelNotice === notice) return;
  modelNotice = notice;
  modelListeners.forEach(listener => listener());
}

async function fetchResponse(path: string, init?: RequestInit) {
  let response: Response;
  try {
    response = await fetch(API_BASE + path, { cache: "no-store", ...init });
  } catch {
    throw new ApiError(`Cannot reach the API at ${API_BASE}.`, 0);
  }
  if (!response.ok) {
    const payload: { detail?: unknown } | null = await response.json().catch(() => null);
    const detail = payload?.detail;
    const validation = Array.isArray(detail) ? detail.flatMap(item => (
      item && typeof item.msg === "string" ? [item.msg] : []
    )).join(". ") : "";
    const message = response.status === 503 ? "AI model offline."
      : typeof detail === "string" ? detail : validation || `Request failed (HTTP ${response.status}).`;
    throw new ApiError(message, response.status, detail);
  }
  return response;
}

async function request<T>(path: string, fixture?: () => T, init?: RequestInit): Promise<T> {
  if (USE_MOCKS && fixture) return fixture();
  const read = !init?.method || init.method === "GET";
  const requestKey = `${init?.method ?? "GET"} ${path}`;
  try {
    const response = await fetchResponse(path, init);
    const result = await response.json() as T;
    if (typeof window !== "undefined") {
      if (read) cachedReads.set(path, result);
      if (modelNoticeRequest === requestKey) notifyModel(null);
    }
    return result;
  } catch (error) {
    if (error instanceof ApiError && error.status === 503) {
      if (read && cachedReads.has(path)) {
        notifyModel("cached", requestKey);
        return cachedReads.get(path) as T;
      }
      notifyModel("offline", requestKey);
    }
    throw error;
  }
}
function found<T>(value: T | undefined): T {
  if (value === undefined) throw new ApiError("This record could not be found.", 404);
  return value;
}
function unavailable(): never { throw new ApiError("This action is outside the mock workspace preview.", 501); }
function query(values: object) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value !== undefined && value !== "") params.set(key, String(value));
  return params.size ? `?${params}` : "";
}
const json = (method: "POST" | "PATCH", value?: object): RequestInit =>
  value ? { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) } : { method };
const shipment = (id: number) => found(mock.shipments.find(item => item.id === id));
const document = (id: number) => found(mock.documents.find(item => item.id === id));
const issue = (id: number) => found(mock.issues.find(item => item.id === id));
function addUpload(id: number, file: File, docType: DocType): Document {
  const name = file.name.toLowerCase();
  const source_format = name.endsWith(".pdf") ? "pdf" : name.endsWith(".xlsx") ? "xlsx"
    : name.endsWith(".csv") ? "csv" : name.endsWith(".eml") ? "email" : "image";
  const latest = mock.documents.filter(d => d.shipment_id === id && d.doc_type === docType).at(-1);
  const row: Document = { id: Math.max(0, ...mock.documents.map(d => d.id)) + 1, shipment_id: id,
    doc_type: docType, source_format, channel: "web", file_path: file.name, sha256: "synthetic",
    version: (latest?.version ?? 0) + 1, supersedes_id: latest?.id ?? null, status: "uploaded",
    progress: null, error: null, classification_pending: false, type_override: false, created_at: new Date().toISOString() };
  mock.documents.push(row);
  const counts = shipment(id).counts;
  counts.documents++;
  counts.docs_total++;
  return row;
}

export const api = {
  health: () => request<{ status: string; provider: string; ollama: Record<string, unknown> }>("/health", () => ({status:"ok", provider:"mock", ollama:{}})),
  getConfig: () => request<ApiConfig>("/config", () => ({
    usd_inr: 92, usd_inr_note: "Mock rate", whatsapp_mode: "simulator", whatsapp_provider: "meta",
  })),
  getQueue: async (): Promise<QueueItem[]> => (await request<QueueResponse[]>("/queue", mock.queue)).map(row => ({
    shipment: row, score: row.score, level: row.level, factors: row.factors.map(f => ({ ...f, name: f.label })),
    override: row.override, override_reason: row.override?.reason ?? null, next_action: row.next_action, open_issues: row.open_issues,
    open_issues_by_severity: row.open_issues_by_severity, exposure_inr: row.exposure_inr,
  })),
  listShipments: () => request<ShipmentSummary[]>("/shipments", () => mock.shipments.map(s => ({
    ...s, open_issues: s.counts.open_issues, missing_documents: s.counts.missing_documents.length }))),
  createShipment: (data: ShipmentInput) => request<Shipment>("/shipments", () => {
    if (mock.shipments.some(s => s.ref.toUpperCase() === data.ref.toUpperCase())) throw new ApiError("Shipment reference already exists.", 409);
    return mock.createShipment(data);
  }, json("POST", data)),
  getShipment: (id: number) => request<ShipmentDetail>(`/shipments/${id}`, () => shipment(id)),
  listDocuments: (id: number) => request<Document[]>(`/shipments/${id}/documents`, () => mock.documents.filter(d => d.shipment_id === id)),
  uploadDocument: (id: number, file: File, docType?: DocType) => {
    const body = new FormData();
    body.append("file", file);
    if (docType) body.append("doc_type", docType);
    return request<{ document: Document; duplicate: boolean; message?: string; attachments: Document[] }>(`/shipments/${id}/documents`,
      () => ({ document: addUpload(id, file, docType ?? "OTHER"), duplicate: false, attachments: [] }), { method: "POST", body });
  },
  getDocument: (id: number) => request<Document>(`/documents/${id}`, () => document(id)),
  useDocumentAnyway: (id: number, actor: string) => request<Document>(`/documents/${id}/use-anyway`, () => document(id), json("POST", {actor})),
  moveDocumentToMatch: (id: number, actor: string) => request<Document>(`/documents/${id}/move-to-match`, () => document(id), json("POST", {actor})),
  documentFileUrl: (id: number) => `${API_BASE}/documents/${id}/file`,
  getDocumentFile: async (id: number) => {
    if (USE_MOCKS) throw new ApiError("Synthetic files have no preview in this build.", 404);
    return (await fetchResponse(`/documents/${id}/file`)).blob();
  },
  getDocumentPages: (id: number) => request<DocumentPage[]>(`/documents/${id}/pages`, () => []),
  extractDocument: (id: number) => request<{document: Document; queued: boolean}>(`/documents/${id}/extract`, () => ({document: document(id), queued: false}), json("POST")),
  extractAll: (id: number) => request<{queued_document_ids: number[]}>(`/shipments/${id}/extract-all`, () => ({queued_document_ids: []}), json("POST")),
  getFields: (id: number) => request<ExtractedField[]>(`/documents/${id}/fields`, () => mock.fields(id)),
  updateDocument: (id: number, doc_type: DocType) => request<Document>(`/documents/${id}`, () => Object.assign(document(id), {doc_type}), json("PATCH", {doc_type})),
  confirmField: (id: number, value?: string | number) => request<ExtractedField>(`/extracted-fields/${id}`, () => found(mock.confirmMockField(id, value)), json("PATCH", {value, confirm:true})),
  getRecord: (id: number) => request<ShipmentField[]>(`/shipments/${id}/record`, () => []),
  compare: (id: number) => request<CompareMatrix>(`/shipments/${id}/compare`, () => mock.matrix(id)),
  validate: (id: number) => request<Issue[]>(`/shipments/${id}/validate`, () => mock.issues.filter(i => i.shipment_id === id), json("POST")),
  listIssues: (id: number, status?: IssueStatus) => request<Issue[]>(`/shipments/${id}/issues${query({status})}`, () => mock.issues.filter(i => i.shipment_id === id && (!status || i.status === status))),
  dismissIssue: (id: number, reason: string) => request<Issue>(`/issues/${id}/dismiss`, () => issue(id), json("POST", {reason})),
  suggestIssue: (id: number) => request<Issue>(`/issues/${id}/suggest`, () => issue(id), json("POST")),
  acceptIssue: (id: number, actor: string, value?: string | number) => request<{issue: Issue; approval: Approval | null}>(`/issues/${id}/accept`, () => ({issue: issue(id), approval: null}), json("POST", {actor,value})),
  listApprovals: (status?: ApprovalStatus) => request<Approval[]>(`/approvals${query({status})}`, () => mock.approvals.filter(a => !status || a.status === status)),
  decideApproval: (id: number, decision: "approve" | "reject", actor: string, note: string) => request<{issue: Issue; approval: Approval}>(`/approvals/${id}/decide`, () => {
    const approval = found(mock.approvals.find(a => a.id === id));
    Object.assign(approval, {status: decision === "approve" ? "approved" : "rejected", decided_by: actor, note, decided_at: new Date().toISOString()});
    return {issue: issue(approval.issue_id), approval};
  }, json("POST", {decision,actor,note})),
  getIncentives: (id: number) => request<IncentiveResult>(`/shipments/${id}/incentives`, () => id === 1 ? ({primary: mock.trace(), candidates: [mock.trace(21600), mock.trace(24000)]}) : ({primary: mock.trace(0)})),
  simulateIncentives: (shipment_id: number, fob_value: number) => request<IncentiveTrace>("/incentives/simulate", () =>
    [21600, 24000].includes(fob_value) ? mock.trace(fob_value) : {...mock.trace(0), reason: "Only the sample amounts are available in mock mode."}, json("POST", {shipment_id,fob_value})),
  getPriorityHistory: (id: number) => request<PriorityHistoryEntry[]>(`/shipments/${id}/priority-history`, () => []),
  getReadiness: (id: number) => request<Record<"CI" | "PL" | "SB", Readiness>>(`/shipments/${id}/generate/readiness`, () => {
    const empty = {ready:false, missing:[], blocked:[], fields:[]};
    return { CI: empty, PL: empty, SB: empty };
  }),
  generateDocument: (id: number, type: "CI" | "PL" | "SB", force = false) => request<Document>(`/shipments/${id}/generate/${type}${query({force})}`, unavailable, json("POST")),
  search: (params: SearchParams) => request<SearchResult[]>(`/search${query(params)}`, () => mock.search(params)),
  getDocumentVersions: (id: number) => request<DocumentVersion[]>(`/documents/${id}/versions`, () => []),
  getReference: (id: number) => request<Reference>(`/shipments/${id}/reference`, () => ({buyer_name:null, shipments:[], flags:[]})),
  getTimeline: (id: number) => request<TimelineEntry[]>(`/shipments/${id}/timeline`, () => []),
  getRules: () => request<{rodtep: RuleVersion[]; cargo_requirements: CargoRequirement[]}>("/rules", () => ({rodtep:[mock.rule], cargo_requirements:mock.requirements})),
  simulateChat: (clientId: number, text: string, file?: File) => {
    const body = new FormData();
    body.append("client_id", String(clientId));
    if (text) body.append("text", text);
    if (file) body.append("file", file);
    return request<{accepted: number; channel: string}>("/chat/simulate", () => {
      mock.messages.push({id: mock.messages.length + 1, client_id: clientId, shipment_id:null, channel:"simulated",
        direction:"in", body: text || file?.name || null, ts: new Date().toISOString(), attachment_document_id:null,
        wa_message_id:null, delivery_status:null, delivery_error_code:null, delivery_error_title:null});
      return {accepted:1, channel:"simulated"};
    }, {method:"POST", body});
  },
  getMessages: (id: number, since?: string) => request<Message[]>(`/clients/${id}/messages${query({since})}`, () => mock.messages.filter(m => m.client_id === id && (!since || m.ts > since))),
  getNotifications: () => request<Notification[]>("/notifications", () => []),
  requestFromClient: (id: number) => request<Message>(`/issues/${id}/request-from-client`, unavailable, json("POST")),
  verifyWebhook: async (token: string, challenge: string) => {
    if (USE_MOCKS) return challenge;
    const response = await fetch(`${API_BASE}/whatsapp/webhook${query({
      "hub.mode":"subscribe", "hub.verify_token":token, "hub.challenge":challenge,
    })}`);
    if (!response.ok) throw new ApiError("Webhook verification failed.", response.status);
    return response.text();
  },
  postWebhook: (body: string, signature: string) => request<{accepted:number}>("/whatsapp/webhook", () => ({accepted:0}), {
    method:"POST", body, headers:{"Content-Type":"application/json","X-Hub-Signature-256":signature},
  }),
};
