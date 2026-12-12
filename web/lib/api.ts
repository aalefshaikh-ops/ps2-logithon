// Typed client for the ExportAlpha API. Contract source: api/openapi.json (docs/04_DATA_SCHEMA.md).
// NEXT_PUBLIC_API_URL may be absolute (http://localhost:8000) or a relative proxy path (/api).

const BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

export const API_BASE = BASE;

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...(init?.headers ?? {}) },
      cache: "no-store",
    });
  } catch (err) {
    throw new ApiError(
      `Cannot reach the API at ${BASE}. Is it running? (${err instanceof Error ? err.message : "network error"})`,
      0,
    );
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep the status line
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export type PriorityLevel = "P0" | "P1" | "P2" | "P3" | string;
export type DocType = "PO" | "CI" | "PL" | "SI" | "SB" | "DRUG_EXPORT_LICENCE" | "MSDS" | "HEALTH_CERT" | "OTHER";

export interface Shipment {
  id: number;
  ref: string;
  client_id: number;
  cargo_type: string;
  product: string | null;
  origin_port: string | null;
  dest_port: string | null;
  dest_country: string | null;
  incoterm: string | null;
  currency: string | null;
  filing_deadline: string | null;
  status: string;
  priority_score: number | null;
  priority_level: PriorityLevel | null;
  priority_factors_json: string | null;
  created_at: string;
}

export interface ShipmentDetail extends Shipment {
  counts: { documents: number; open_issues: number };
}

export interface DocumentRecord {
  id: number;
  shipment_id: number;
  doc_type: DocType;
  source_format: string;
  channel: string;
  file_path: string;
  sha256: string;
  version: number;
  supersedes_id: number | null;
  status: string;
  created_at: string;
}

export interface ExtractedField {
  id: number;
  document_id: number;
  field_key: string;
  raw_value: string | null;
  normalized_value: string | null;
  confidence: number;
  page: number | null;
  source_snippet: string | null;
  bbox: [number, number, number, number] | null;
  needs_confirmation: boolean;
  verified_by: string | null;
}

export interface Health {
  status: string;
  provider: string;
  ollama: { reachable: boolean; model: string; model_present: boolean } | Record<string, unknown>;
}

export const api = {
  health: () => request<Health>("/health"),
  listShipments: () => request<Shipment[]>("/shipments"),
  getShipment: (id: number) => request<ShipmentDetail>(`/shipments/${id}`),
  listDocuments: (shipmentId: number) => request<DocumentRecord[]>(`/shipments/${shipmentId}/documents`),
  uploadDocument: (shipmentId: number, file: File, docType?: DocType) => {
    const body = new FormData();
    body.append("file", file);
    if (docType) body.append("doc_type", docType);
    return request<{ document: DocumentRecord; duplicate: boolean; attachments: DocumentRecord[] }>(
      `/shipments/${shipmentId}/documents`,
      { method: "POST", body },
    );
  },
  extractDocument: (documentId: number) =>
    request<{ document: DocumentRecord; cache_hit: boolean; fields: ExtractedField[] }>(
      `/documents/${documentId}/extract`,
      { method: "POST" },
    ),
  getFields: (documentId: number) => request<ExtractedField[]>(`/documents/${documentId}/fields`),
  documentFileUrl: (documentId: number) => `${BASE}/documents/${documentId}/file`,
};
