export const docTypes = ["PO", "CI", "PL", "SI", "SB", "DRUG_EXPORT_LICENCE", "MSDS", "HEALTH_CERT", "OTHER"] as const;
export type DocType = (typeof docTypes)[number];
export type PriorityLevel = "P0" | "P1" | "P2" | "P3";
export type Severity = "high" | "medium" | "low";
export type IssueStatus = "open" | "fix_suggested" | "pending_approval" | "resolved" | "dismissed";
export type ApprovalStatus = "pending" | "approved" | "rejected";
export interface Client { id: number; company_id: number; name: string; whatsapp_number: string | null; email: string | null }
export interface ShipmentInput {
  ref: string; client_id: number; cargo_type: string; product?: string | null; origin_port?: string | null;
  dest_port?: string | null; dest_country?: string | null; incoterm?: string | null; currency?: string | null;
}
export interface Shipment extends Required<ShipmentInput> {
  id: number; filing_deadline: string | null; status: string; priority_score: number | null;
  priority_level: PriorityLevel | null; priority_factors_json: string | null; created_at: string;
  client_name?: string;
}
export interface ShipmentSummary extends Shipment { open_issues: number; missing_documents: number }
export interface ShipmentDetail extends Shipment {
  counts: { documents: number; docs_total: number; docs_extracted: number; open_issues: number;
    open_issues_by_severity: Record<Severity, number>; missing_documents: DocType[] };
}
export interface Document {
  id: number; shipment_id: number; doc_type: DocType; source_format: "pdf" | "image" | "xlsx" | "csv" | "email";
  channel: "web" | "whatsapp" | "email" | "generated" | "simulated"; file_path: string; sha256: string;
  version: number; supersedes_id: number | null; status: "uploaded" | "extracting" | "extracted" | "failed";
  progress: string | null; error: string | null; classification_pending: boolean; type_override: boolean; created_at: string;
  held?: boolean; hold?: DocumentHold | null;
}
export interface DocumentHold {
  reasons: string[]; codes: string[]; cleared_by: string | null;
  likely_match: {shipment_id: number; ref: string; client_id: number; client_name: string | null; same_client: boolean} | null;
}
export type DocumentRecord = Document;
export interface Box { page: number; x0: number; top: number; x1: number; bottom: number; page_w: number; page_h: number }
export type SourceKind = "pdf_text" | "vision" | "cell" | "email_text" | null;
export interface ExtractedField {
  id: number; document_id: number; field_key: string; raw: string | null; normalized: string | null;
  raw_value: string | null; normalized_value: string | null; confidence: number; needs_confirmation: boolean;
  confidence_detail: { evidence: number; format: number; consistency: number; model: number; weighted_score: number; numeric_parse_failed?: boolean; evidence_basis?: "corroborated" | "snippet" | "unverified" } | null;
  page: number | null; bbox_json: Box | null; bbox: Box | null; source_snippet: string | null;
  source_kind: SourceKind; verified_by: string | null; verified_at: string | null;
}
export interface IssueValue { document_id: number; doc_type: DocType; value: string | null; source_snippet: string | null }
export interface Issue {
  id: number; shipment_id: number; issue_key: string | null; kind: "mismatch" | "missing_field" | "missing_document" | "wrong_document";
  field_key: string | null; required_doc_type: DocType | null; document_ids_json: number[]; values_json: IssueValue[];
  severity: Severity; inr_impact: number | null; status: IssueStatus; majority_value: string | null; note: string | null;
  suggested_value: string | null; suggestion_document_id: number | null; suggestion_reason: string | null;
  suggestion_method: "llm" | "rule" | null;
  resolution_json: { value: string; method: string; documents_needing_correction: DocType[] } | null;
  decision_hash: string | null; created_at: string; resolved_at: string | null;
}
export interface Approval {
  id: number; issue_id: number; field_key: string; before_value: string | null; after_value: string | null;
  inr_impact: number | null; status: ApprovalStatus; source_document_id: number | null; values_hash: string | null;
  requested_by: string | null; decided_by: string | null; note: string | null; decided_at: string | null;
}
export interface RuleVersion {
  id: number; scheme: string; hs_prefix: string; rate_pct: number; cap_per_unit: number | null;
  effective_from: string; effective_to: string | null; source_ref: string | null; note: string | null;
}
export interface CargoRequirement { cargo_type: string; required_doc_type: DocType; regulatory: boolean }
export interface AuditEvent { id: number; actor: string; action: string; entity: string; entity_id: number | null; before_json: string | null; after_json: string | null; ts: string }
export interface Message {
  id: number; client_id: number; shipment_id: number | null; channel: "whatsapp" | "simulated"; direction: "in" | "out";
  body: string | null; attachment_document_id: number | null; wa_message_id: string | null; ts: string;
  delivery_status: "queued" | "sent" | "delivered" | "read" | "failed" | null;
  delivery_error_code: number | null; delivery_error_title: string | null;
}
export interface ApiConfig {
  usd_inr: number; usd_inr_note: string; whatsapp_mode: "live" | "simulator"; whatsapp_provider: "meta" | "twilio";
}
export interface Notification { id: number; shipment_id: number; kind: string; title: string; body: string; read: boolean; ts: string }
export interface QueueFactor { key: string; label: string; value: number; weight: number; contribution: number; detail: string }
export interface QueueResponse extends Shipment {
  score: number; level: PriorityLevel; factors: QueueFactor[];
  override: { rule: string; min_level: PriorityLevel; reason: string } | null;
  next_action: string; responsible: string; escalate_by: string; open_issues: number;
  open_issues_by_severity: Record<Severity, number>; exposure_inr: number; missing_documents: DocType[]; documents_checked: number;
}
export interface QueueItem {
  shipment: Shipment; score: number; level: PriorityLevel; factors: (QueueFactor & { name: string })[];
  override: QueueResponse["override"]; override_reason: string | null; next_action: string; open_issues: number;
  open_issues_by_severity: Record<Severity, number>; exposure_inr: number; documents_checked: number;
}
export interface PriorityState {
  score: number | null; level: PriorityLevel | null; factors?: QueueFactor[]; override?: QueueResponse["override"];
  next_action?: string; responsible?: string; escalate_by?: string;
}
export interface PriorityHistoryEntry { id: number; ts: string; actor: string; before: PriorityState | null; after: PriorityState | null }
export interface IncentiveTrace {
  inputs: { field: string; value: string | number | null; currency: string | null; source_document_id: number | null; doc_type: DocType | null; shipment_field_status: string | null }[];
  fx: { pair: string; rate: number; note: string } | null;
  rule: Pick<RuleVersion, "id" | "scheme" | "hs_prefix" | "rate_pct" | "effective_from" | "source_ref" | "note"> | null;
  formula: string | null; result_inr: number | null; status: "ok" | "withheld"; reason?: string; delta_inr?: number | null;
}
export interface ShipmentField { id: number; shipment_id: number; field_key: string; value: string | null; source_document_id: number | null; status: "unverified" | "verified" | "approved"; updated_by: string | null; updated_at: string }
export interface CompareMatrix {
  columns: { doc_type: DocType; document_id: number; version: number; filename: string }[];
  rows: { field_key: string; label: string; cells: Partial<Record<DocType, {
    value: string; confidence: number; needs_confirmation: boolean; extracted_field_id: number; bbox_json: Box | null; source_kind: SourceKind;
  } | null>>; status: "match" | "mismatch" | "missing" | "single"; issue_id?: number; note?: string }[];
}
export interface SearchParams { q?: string; buyer?: string; hs?: string; doc_type?: DocType | ""; limit?: number }
export interface SearchResult { type: "document" | "shipment"; shipment_ref: string; document_id: number | null; doc_type: DocType | null; version: number | null; snippet: string; created_at: string }
export interface Readiness { ready: boolean; missing: string[]; blocked: string[]; fields: { field_key: string; value: string | null; status: ShipmentField["status"]; issue_ids: number[]; source_document: {document_id: number; doc_type: DocType; filename: string} | null }[] }
export interface DocumentVersion { document_id: number; doc_type: DocType; version: number; filename: string; created_at: string; supersedes_id: number | null; changed_fields: {field_key: string; before: string | null; after: string | null}[] }
export interface TimelineEntry { type: "audit" | "message"; id: number; ts: string; title: string; actor: string; action?: string; entity?: string; entity_id?: number | null; body?: string; channel?: string;
  direction?: "in" | "out"; summary?: string | null; before_json?: string | null; after_json?: string | null; before?: unknown; after?: unknown }
export interface Reference { buyer_name: string | null; shipments: {shipment_ref: string; created_at: string; hs_code: string | null; unit_price: string | null; currency: string | null; incoterm: string | null}[]; flags: {field_key: string; current_value: string; typical_value: string}[] }

export interface DocumentPage { page: number; width: number; height: number }
export interface IncentiveResult { primary: IncentiveTrace; candidates?: IncentiveTrace[] }
