import type { Approval, CargoRequirement, Client, CompareMatrix, DocType, Document, ExtractedField, IncentiveTrace, Issue, Message, QueueResponse, RuleVersion, SearchParams, SearchResult, ShipmentDetail, ShipmentInput } from "./types";

const stamp = "2026-12-12T08:00:00Z";
export const clients: Client[] = [
  { id: 1, company_id: 1, name: "Konkan Agro Exports", whatsapp_number: null, email: null },
  { id: 2, company_id: 1, name: "Sahyadri Pharma", whatsapp_number: null, email: null },
];
const shipmentDefaults = { product: null, origin_port: null, dest_port: null, dest_country: null, incoterm: null, currency: null, filing_deadline: null, priority_score: null, priority_level: null, priority_factors_json: null, created_at: stamp, status: "awaiting_documents" } satisfies Omit<ShipmentDetail, "id" | "ref" | "client_id" | "cargo_type" | "counts">;
export const shipments: ShipmentDetail[] = [
  { ...shipmentDefaults, id: 1, ref: "SHP-0142", client_id: 1, client_name: clients[0].name, cargo_type: "Agro", product: "Alphonso mango pulp", origin_port: "Nhava Sheva", dest_port: "Jebel Ali", dest_country: "United Arab Emirates", status: "open", incoterm: "FOB", currency: "USD", filing_deadline: "2026-12-15T12:30:00Z", priority_score: 49.09, priority_level: "P2", counts: { documents: 5, docs_total: 5, docs_extracted: 5, open_issues: 4, open_issues_by_severity: {high: 3, medium: 1, low: 0}, missing_documents: [] } },
  { ...shipmentDefaults, id: 2, ref: "SHP-0151", client_id: 2, client_name: clients[1].name, cargo_type: "Pharma", product: "Paracetamol tablets", status: "open", filing_deadline: "2026-12-13T04:00:00Z", priority_score: 72, priority_level: "P1", counts: { documents: 0, docs_total: 0, docs_extracted: 0, open_issues: 1, open_issues_by_severity: {high: 1, medium: 0, low: 0}, missing_documents: ["DRUG_EXPORT_LICENCE"] } },
];
export function createShipment(input: ShipmentInput): ShipmentDetail {
  const result: ShipmentDetail = { ...shipmentDefaults, ...input, id: Math.max(...shipments.map(s => s.id)) + 1,
    client_name: clients.find(c => c.id === input.client_id)?.name,
    counts: { documents: 0, docs_total: 0, docs_extracted: 0, open_issues: 0, open_issues_by_severity: { high: 0, medium: 0, low: 0 }, missing_documents: [] } };
  shipments.push(result);
  return result;
}
export const documents: Document[] = ([
  ["PO", "pdf", "web", "Purchase_Order.pdf"], ["CI", "pdf", "web", "Commercial_Invoice.pdf"],
  ["PL", "xlsx", "web", "Packing_List.xlsx"], ["SI", "email", "email", "Shipping_Instructions.eml"],
  ["SB", "pdf", "web", "Draft_Shipping_Bill.pdf"],
] as const).map(([doc_type, source_format, channel, file_path], i) => ({ id: i + 1, shipment_id: 1, doc_type, source_format, channel, file_path, sha256: "synthetic", version: 1, supersedes_id: null, status: "extracted", progress: null, error: null, classification_pending: false, type_override: false, created_at: stamp }));

const issueBase = { issue_key: null, majority_value: null, required_doc_type: null, note: null, suggested_value: null, suggestion_document_id: null, suggestion_reason: null, suggestion_method: null, resolution_json: null, decision_hash: null, created_at: stamp, resolved_at: null, status: "open" } as const;
const definitions = [
  ["fob_value", "high", 5299.2, [[2, "24000"], [5, "21600"]]],
  ["quantity", "high", null, [[1, "48000"], [2, "48000"], [3, "46800"], [5, "48000"]]],
  ["gross_weight_kg", "medium", null, [[3, "42350"], [4, "43000"], [5, "43000"]]],
  ["hs_code", "high", null, [[4, null]]],
] as const;
export const issues: Issue[] = definitions.map(([field_key, severity, inr_impact, values], i) => ({
  ...issueBase, id: i + 1, shipment_id: 1, kind: i === 3 ? "missing_field" : "mismatch", field_key, severity, inr_impact,
  document_ids_json: values.map(([id]) => id),
  values_json: values.map(([document_id, value]) => ({ document_id, value, doc_type: documents[document_id - 1].doc_type,
    source_snippet: value ? `${field_key.replaceAll("_", " ")} ${value}` : null })),
}));
issues.push({ ...issueBase, id: 5, shipment_id: 2, kind: "missing_document", field_key: null, required_doc_type: "DRUG_EXPORT_LICENCE", severity: "high", inr_impact: null, document_ids_json: [], values_json: [] });
export function matrix(id: number): CompareMatrix {
  if (id !== 1) return { columns: [], rows: [] };
  const byType = (field: number, values: (string | null)[]) => Object.fromEntries(documents.slice(0, 5).map((d, i) =>
    [d.doc_type, values[i] == null ? null : { value: values[i], confidence: i === 2 ? .72 : .98,
      needs_confirmation: i === 2, extracted_field_id: d.id * 100 + field, bbox_json: null, source_kind: d.source_format === "xlsx" ? "cell" : null }]));
  return { columns: documents.slice(0, 5).map(d => ({ doc_type: d.doc_type, document_id: d.id, filename: d.file_path, version: d.version })),
    rows: [
      { field_key: "buyer_name", label: "Buyer name", cells: byType(1, Array(5).fill("Al Noor Foodstuff Trading LLC")), status: "match" },
      { field_key: "hs_code", label: "HS code", cells: byType(2, [null, "20079910", null, null, "20079910"]), status: "missing", issue_id: 4 },
      { field_key: "quantity", label: "Quantity", cells: byType(3, ["48000", "48000", "46800", null, "48000"]), status: "mismatch", issue_id: 2 },
      { field_key: "currency", label: "Currency", cells: byType(4, ["USD", "USD", null, null, "USD"]), status: "match" },
      { field_key: "fob_value", label: "FOB value", cells: byType(5, [null, "24000", null, null, "21600"]), status: "mismatch", issue_id: 1 },
      { field_key: "gross_weight_kg", label: "Gross weight (kg)", cells: byType(6, [null, null, "42350", "43000", "43000"]), status: "mismatch", issue_id: 3 },
    ],
  };
}
const verifiedFields = new Map<number, ExtractedField>();
export function fields(id:number): ExtractedField[] {
  const doc = documents.find(row => row.id === id);
  if (!doc) return [];
  return matrix(doc.shipment_id).rows.flatMap(row => {
    const cell = row.cells[doc.doc_type];
    if (!cell) return [];
    return [verifiedFields.get(cell.extracted_field_id) ?? {
      id:cell.extracted_field_id, document_id:id, field_key:row.field_key, raw:cell.value, normalized:cell.value,
      raw_value:cell.value, normalized_value:cell.value, confidence:cell.confidence, needs_confirmation:cell.needs_confirmation,
      confidence_detail:{evidence:.7, format:1, consistency:1, model:.95, weighted_score:cell.confidence},
      page:null, bbox_json:null, bbox:null, source_snippet:`${row.label} ${cell.value}`, source_kind:cell.source_kind,
      verified_by:null, verified_at:null,
    }];
  });
}
export function confirmMockField(id:number, value?:string|number): ExtractedField | undefined {
  const field = fields(Math.floor(id / 100)).find(row => row.id === id);
  if (!field) return undefined;
  const text = value === undefined ? field.normalized : String(value);
  const result = {...field, raw:text, normalized:text, raw_value:text, normalized_value:text, confidence:1,
    needs_confirmation:false, verified_by:"user", verified_at:new Date().toISOString()};
  verifiedFields.set(id,result);
  return result;
}
export function queue(): QueueResponse[] {
  return [shipments[1], shipments[0]].map((s, i) => ({
    ...s, score: s.priority_score ?? 0, level: s.priority_level ?? "P3",
    factors: ([
      ["deadline", "Filing deadline", i ? 50 : 100, .3, i ? "Due within 3 days" : "Due within 24 hours"],
      ["missing_docs", "Missing documents", i ? 0 : 100, .25, i ? "Required documents present" : "Drug export licence missing"],
      ["compliance", "Compliance", i ? 100 : 40, .2, i ? "3 high and 1 medium issue" : "1 high issue"],
      ["exposure", "Incentive exposure", i ? 73.93 : 0, .15, i ? "₹5,299.20" : "₹0.00"],
      ["cargo", "Cargo sensitivity", i ? 30 : 90, .1, s.cargo_type],
    ] as const).map(([key, label, value, weight, detail]) => ({ key, label, value, weight, detail, contribution: value * weight })),
    override: i ? null : { rule: "missing_regulatory_document", min_level: "P1", reason: "A required regulatory document is missing" },
    next_action: i ? "Resolve FOB conflict between CI and SB" : "Obtain drug export licence",
    responsible: "Export desk", escalate_by: s.filing_deadline ?? stamp, open_issues: s.counts.open_issues,
    open_issues_by_severity: s.counts.open_issues_by_severity, exposure_inr: i ? 5299.2 : 0, documents_checked: 5,
    missing_documents: s.counts.missing_documents,
  }));
}
export const rule: RuleVersion = { id: 1, scheme: "RoDTEP", hs_prefix: "20079910", rate_pct: 2.4,
  cap_per_unit: null, effective_from: "2024-10-10", effective_to: null,
  source_ref: "DGFT Appendix 4R, Notification 32/2024-25 dated 30.09.2024", note: "Value cap not modelled; verify on dgft.gov.in" };
export const requirements: CargoRequirement[] = ["general", "pharma", "chemicals", "food"].flatMap(cargo_type =>
  (["PO", "CI", "PL", "SI"] as DocType[]).map(required_doc_type => ({ cargo_type, required_doc_type, regulatory: false })));
requirements.push({ cargo_type: "pharma", required_doc_type: "DRUG_EXPORT_LICENCE", regulatory: true },
  { cargo_type: "chemicals", required_doc_type: "MSDS", regulatory: false },
  { cargo_type: "food", required_doc_type: "HEALTH_CERT", regulatory: false });
export function trace(value?: number): IncentiveTrace {
  if (value === undefined || value <= 0) return { status: "withheld", inputs: [], rule: null, fx: null, result_inr: null, formula: null, reason: value === undefined ? "FOB conflict between documents" : "A positive FOB value is required" };
  const result = value === 21600 ? 47692.8 : 52992;
  return { status: "ok", inputs: [{ field: "fob_value", value, currency: "USD", source_document_id: value === 21600 ? 5 : 2,
    doc_type: value === 21600 ? "SB" : "CI", shipment_field_status: null }],
    rule, fx: { pair: "USD/INR", rate: 92, note: "CBIC Notification No. 34/2026-Customs (N.T.), export rate, w.e.f. 04-12-2026" }, result_inr: result,
    formula: value === 21600 ? "21,600.00 USD × 92.00 × 2.40% = ₹47,692.80" : "24,000.00 USD × 92.00 × 2.40% = ₹52,992.00",
  };
}
export const approvals: Approval[] = [{ id: 1, issue_id: 1, field_key: "fob_value", before_value: "21600", after_value: "24000", inr_impact: 5299.2, status: "pending", source_document_id: 2, values_hash: null, requested_by: "Export desk", decided_by: null, note: null, decided_at: null }];
const noDelivery = {delivery_status: null, delivery_error_code: null, delivery_error_title: null};
export const messages: Message[] = [
  { ...noDelivery, id: 1, client_id: 1, shipment_id: 1, channel: "simulated", direction: "in", body: "I’ve sent the draft shipping bill for SHP-0142.", attachment_document_id: 5, wa_message_id: null, ts: stamp },
  { ...noDelivery, id: 2, client_id: 1, shipment_id: 1, channel: "simulated", direction: "out", body: "FOB value: CI says 24,000 USD and SB says 21,600 USD. Please confirm or send a corrected shipping bill.", attachment_document_id: null, wa_message_id: null, ts: "2026-12-12T08:01:00Z" },
];
export function search(params: SearchParams): SearchResult[] {
  const needle = params.q?.trim().toLowerCase() ?? "";
  const results: SearchResult[] = [...shipments.filter(() => !params.doc_type && !params.hs)
    .map(s => ({ type: "shipment" as const, shipment_ref: s.ref, document_id: null,
      doc_type: null, version: null, snippet: s.client_name ?? s.ref, created_at: s.created_at })),
    ...documents.filter(d => !params.doc_type || d.doc_type === params.doc_type)
      .filter(d => !params.hs || (d.shipment_id === 1 && ["CI", "SB"].includes(d.doc_type) && "20079910".startsWith(params.hs)))
      .map(d => ({ type: "document" as const, shipment_ref: shipments.find(s => s.id === d.shipment_id)?.ref ?? "",
        document_id: d.id, doc_type: d.doc_type, version: d.version, snippet: d.file_path, created_at: d.created_at }))];
  return results.filter(r => {
    const buyer = r.shipment_ref === "SHP-0142" ? "Al Noor Foodstuff Trading LLC" : "";
    return [r.shipment_ref, r.snippet, buyer].some(v => v.toLowerCase().includes(needle))
      && (!params.buyer || buyer.toLowerCase().includes(params.buyer.toLowerCase()));
  }).slice(0, params.limit ?? 25);
}
