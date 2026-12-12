# 04 · Data Schema (SQLite, SQLAlchemy)

## Tables
```
company(id PK, name, priority_weights_json)
client(id PK, company_id FK, name, whatsapp_number UNIQUE, email)
shipment(id PK, ref UNIQUE, client_id FK, cargo_type, product, origin_port, dest_port,
         dest_country, incoterm, currency, filing_deadline, status,
         priority_score, priority_level, priority_factors_json, created_at)
shipment_field(id PK, shipment_id FK, field_key, value, source_document_id FK NULL,
               status[unverified|verified|approved], updated_by, updated_at)   -- the verified record
document(id PK, shipment_id FK, doc_type, source_format, channel[web|whatsapp|email|generated|simulated],
         file_path, sha256, version, supersedes_id FK NULL, status[uploaded|extracting|extracted|failed],
         progress, error, classification_pending, type_override, text_content, created_at)
extracted_field(id PK, document_id FK, field_key, raw_value, normalized_value, confidence,
                confidence_detail, page, bbox_json, source_snippet, source_kind, verified_by, verified_at)
issue(id PK, shipment_id FK, issue_key UNIQUE per shipment,
      kind[mismatch|missing_field|missing_document], field_key, required_doc_type, majority_value, note,
      document_ids_json, values_json, severity[high|medium|low], inr_impact NULL,
      status[open|fix_suggested|pending_approval|resolved|dismissed],
      suggested_value, suggestion_document_id, suggestion_reason, suggestion_method,
      resolution_json, decision_hash, created_at, resolved_at)
approval(id PK, issue_id FK, field_key, before_value, after_value, inr_impact,
         status[pending|approved|rejected], source_document_id, values_hash, requested_by, decided_by, note, decided_at)
rule_version(id PK, scheme, hs_prefix, rate_pct, cap_per_unit NULL, effective_from, effective_to NULL,
             source_ref, note)
cargo_requirement(cargo_type, required_doc_type, regulatory BOOL)
message(id PK, client_id FK, shipment_id FK NULL, channel, direction[in|out], body,
        attachment_document_id FK NULL, wa_message_id UNIQUE NULL, ts)
notification(id PK, shipment_id FK, kind, title, body, read, ts)
whatsapp_receipt(wa_message_id PK, ts)
chat_context(client_id FK, channel, shipment_id FK NULL, filename, attachment)
audit_event(id PK, actor, action, entity, entity_id, before_json, after_json, ts)   -- insert only
doc_fts  (FTS5: document_id, shipment_ref, buyer, doc_type, text)
```

## Enums
doc_type: PO, CI, PL, SI, SB, DRUG_EXPORT_LICENCE, MSDS, HEALTH_CERT, OTHER
source_format: pdf, image, xlsx, csv, email

shipment status starts at `awaiting_documents` and becomes `open` on the first upload.

## Canonical field keys (api/app/fields.py)
po_no, invoice_no, invoice_date, buyer_name, buyer_address, seller_name, seller_iec, consignee,
product_description, hs_code, quantity, unit, unit_price, total_value, currency, incoterm,
fob_value, net_weight_kg, gross_weight_kg, package_count, port_of_loading, port_of_discharge,
destination_country

## Required fields per doc type
| Field | PO | CI | PL | SI | SB |
|---|---|---|---|---|---|
| po_no | ✓ | ✓ | | | |
| invoice_no / date | | ✓ | ✓ | | ✓ |
| buyer_name | ✓ | ✓ | ✓ | ✓ | ✓ |
| seller_name / iec | ✓ | ✓ | | ✓ | ✓ |
| consignee | | ✓ | ✓ | ✓ | ✓ |
| product_description | ✓ | ✓ | ✓ | ✓ | ✓ |
| hs_code | | ✓ | | ✓ | ✓ |
| quantity / unit | ✓ | ✓ | ✓ | | ✓ |
| unit_price | ✓ | ✓ | | | |
| total_value / currency | ✓ | ✓ | | | ✓ |
| incoterm | ✓ | ✓ | | ✓ | |
| fob_value | | ✓ | | | ✓ |
| net / gross weight | | | ✓ | ✓ | ✓ |
| package_count | | | ✓ | ✓ | ✓ |
| ports / dest country | | ✓ | | ✓ | ✓ |

## Seed
- Company "Demo Forwarders", clients: Konkan Agro Exports, Sahyadri Pharma.
- SHP-0142 (general/agro, UAE Jebel Ali, USD) files in 3 days. SHP-0151 (pharma) files in 20 hours. Deadlines are relative to seed time.
- rule_version: RoDTEP, HS prefix `20079910`, rate 2.4%, effective 2024-10-10. Source: DGFT Appendix 4R, Notification 32/2024-25 dated 2024-09-30. Per-unit value cap omitted from the seed.
- cargo_requirement: general → PO, CI, PL, SI; pharma → + DRUG_EXPORT_LICENCE (regulatory); chemicals → + MSDS; food → + HEALTH_CERT.

## API contract (source of truth = FastAPI /openapi.json; web types generated or mirrored in web/lib/api.ts)
```
GET  /health
GET  /queue                     (score, factors, overrides, actions, issue counts, exposure)
GET  /shipments                 (includes open_issues and missing_documents counts)
POST /shipments
GET  /shipments/{id}            (includes counts and priority fields)
GET  /shipments/{id}/documents  POST /shipments/{id}/documents (multipart)
GET  /documents/{id}            (status, progress, error)
GET  /documents/{id}/file       GET /documents/{id}/pages [{page, width, height}]
POST /documents/{id}/extract    (202 {document, queued})
POST /shipments/{id}/extract-all (202 {queued_document_ids})
GET  /documents/{id}/fields     (values, confidence, source and verification)
PATCH /documents/{id}           ({doc_type}, returns document and queues extraction on change)
PATCH /extracted-fields/{id}    ({value?, confirm: true}, returns updated field)
GET  /shipments/{id}/record     ([{id, shipment_id, field_key, value, source_document_id, status, updated_by, updated_at}])
GET  /shipments/{id}/compare    ({columns, rows})
POST /shipments/{id}/validate   (revalidates and returns issue rows with history)
GET  /shipments/{id}/issues     (?status=open|fix_suggested|pending_approval|resolved|dismissed)
POST /issues/{id}/dismiss       ({reason}, returns updated issue)
POST /issues/{id}/suggest       POST /issues/{id}/accept {value?, actor}
GET  /approvals?status=         POST /approvals/{id}/decide {decision, note, actor}
GET  /shipments/{id}/incentives POST /incentives/simulate {shipment_id, fob_value}
GET  /shipments/{id}/priority-history
GET  /shipments/{id}/generate/readiness
POST /shipments/{id}/generate/{doc_type}?force=false
GET  /search?q=&buyer=&hs=&doc_type=&limit=
GET  /documents/{id}/versions
GET  /shipments/{id}/reference   GET /shipments/{id}/timeline
GET  /rules                     (rodtep + cargo_requirements; see API_CHANGES.md)
POST /admin/reset-demo          (DEMO_MODE only, loopback only)
POST /chat/simulate (multipart client_id, text?, file?)
GET  /clients/{id}/messages?since=
GET  /notifications
POST /issues/{id}/request-from-client
GET/POST /whatsapp/webhook
```


## Fields viewer

`GET /documents/{id}/fields` returns `id`, `document_id`, `field_key`, `raw`, `normalized`,
`confidence`, `confidence_detail`, `needs_confirmation`, `page`, `bbox_json`, `source_snippet`,
`source_kind`, `verified_by`, and `verified_at`. The aliases `raw_value`, `normalized_value`,
and `bbox` are also available.

- `pdf_text` can have `bbox_json = {page, x0, top, x1, bottom, page_w, page_h}`. Coordinates use PDF points from the top-left of the page. Page numbers start at 1.
- `vision` has a nullable model snippet and null bbox. Page dimensions are in PDF points for PDFs and pixels for images. Spreadsheet and email page lists are empty.
- `cell` uses a verified `Sheet!B7` reference for XLSX matches. `email_text` uses an email body snippet.
- `confidence_detail` exposes `evidence`, `format`, `consistency`, `model`, and `weighted_score`. Format and arithmetic failures are capped at 0.74 so the 0.75 threshold catches them. Confirming a value sets confidence to 1.0 and keeps the component scores.
- A populated numeric value that fails parsing remains unnormalized, includes `confidence_detail.numeric_parse_failed: true`, and has confidence capped at 0.5.
- Existing populated S1 fields may have null evidence metadata and need review until extraction or confirmation computes it. Empty fields have `needs_confirmation: false`. The fields list includes empty fields only when required by the document type.
- The verified record selects eligible values by CI > PO > SI > PL > SB, then other types. Within a type, newer versions and document IDs take precedence. A conflict stays unverified until a user confirms the selected value.


## Comparison and issue lifecycle

- Comparison columns contain `doc_type`, `document_id`, `version`, and `filename` for the latest known version of each type, ordered PO, CI, PL, SI, SB, then other types.
- Rows follow the canonical field order and include fields with a value or a requirement on any column. Each row has `field_key`, `label`, `cells`, `status`, and an optional `issue_id`. Cells are keyed by document type and contain `value`, `confidence`, `needs_confirmation`, `extracted_field_id`, `bbox_json`, and `source_kind`, or null.
- Row statuses are `match`, `mismatch`, `missing`, and `single`. A field with both a mismatch and a missing value uses `mismatch`. Money rows withheld for mixed currencies use `single` with a comparison note.
- Issue responses expose `document_ids_json` and `values_json` as arrays. Each evidence row carries `document_id`, `doc_type`, `value`, and `source_snippet`. Missing-document issues use `required_doc_type`. Mismatches can include a `majority_value` and a `note`. `inr_impact` is available for traceable FOB or qualifying total-value mismatches.
- Revalidation runs on upload, extraction, field confirmation or edit, and type override. A superseding upload leaves an existing field finding active while its replacement's fields are unavailable. Revalidation preserves dismissals for unchanged values and resolves findings that disappear.
- Shipment detail counts include `documents`, `docs_total`, `docs_extracted`, `open_issues`, `open_issues_by_severity`, and a `missing_documents` list of document types. Shipment list rows include integer `open_issues` and `missing_documents`.


## Incentives, priority and generation

RoDTEP traces include source document and shipment-field status per input, the configured
FX input (₹92.00/USD by default), the selected rule and its source, a formula, and a result or withholding reason. See [reference data and source limitations](../README.md#reference-data-and-demo-results).
The queue returns weighted factors and a separate level override. Dismissed and resolved
findings are excluded from open exposure.

Accepting a money-affecting fix creates a pending approval. An approved choice updates
the shipment record, and its evidence hash preserves the resolution while the underlying
values agree with the accepted evidence. A generated document uses shipment fields and
records field provenance in the PDF. Generated files take part in version history and
are excluded from validation comparisons.

## Repository and history

Search returns document and shipment hits with escaped snippets and `<mark>` highlights.
Reference history shows closed shipments for the same buyer and reports differences from
the unique most common past value. Document versions list changes against the saved
predecessor. The timeline combines audit events and messages in newest-first order.
