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
document(id PK, shipment_id FK, doc_type, source_format, channel[web|whatsapp|email|generated],
         file_path, sha256, version, supersedes_id FK NULL, status[uploaded|extracting|extracted|failed],
         progress, error, classification_pending, type_override, text_content, created_at)
extracted_field(id PK, document_id FK, field_key, raw_value, normalized_value, confidence,
                confidence_detail, page, bbox_json, source_snippet, source_kind, verified_by, verified_at)
issue(id PK, shipment_id FK, kind[mismatch|missing_field|missing_document], field_key,
      document_ids_json, values_json, severity[high|medium|low], inr_impact NULL,
      status[open|fix_suggested|pending_approval|resolved|dismissed],
      suggested_value, suggestion_document_id, suggestion_reason, created_at, resolved_at)
approval(id PK, issue_id FK, field_key, before_value, after_value, inr_impact,
         status[pending|approved|rejected], decided_by, note, decided_at)
rule_version(id PK, scheme, hs_prefix, rate_pct, cap_per_unit NULL, effective_from, effective_to NULL,
             source_ref, note)
cargo_requirement(cargo_type, required_doc_type, regulatory BOOL)
message(id PK, client_id FK, shipment_id FK NULL, channel, direction[in|out], body,
        attachment_document_id FK NULL, wa_message_id UNIQUE NULL, ts)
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
- rule_version: RoDTEP, hs_prefix = sample HS, 0.45%, eff 2026-03-23, source_ref "Scenario rate — verify current Appendix 4R before filing".
- cargo_requirement: general → PO, CI, PL, SI; pharma → + DRUG_EXPORT_LICENCE (regulatory); chemicals → + MSDS; food → + HEALTH_CERT.

## API contract (source of truth = FastAPI /openapi.json; web types generated or mirrored in web/lib/api.ts)
```
GET  /health
GET  /queue
GET  /shipments                 POST /shipments
GET  /shipments/{id}            (record + priority + counts)
GET  /shipments/{id}/documents  POST /shipments/{id}/documents (multipart)
GET  /documents/{id}            (status, progress, error)
GET  /documents/{id}/file       GET /documents/{id}/pages [{page, width, height}]
POST /documents/{id}/extract    (202 {document, queued})
POST /shipments/{id}/extract-all (202 {queued_document_ids})
GET  /documents/{id}/fields     (values, confidence, source and verification)
PATCH /documents/{id}           ({doc_type}, returns document and queues extraction on change)
PATCH /extracted-fields/{id}    ({value?, confirm: true}, returns updated field)
GET  /shipments/{id}/record     ([{id, shipment_id, field_key, value, source_document_id, status, updated_by, updated_at}])
GET  /shipments/{id}/compare    (matrix)
POST /shipments/{id}/validate   GET /shipments/{id}/issues
POST /issues/{id}/suggest       POST /issues/{id}/accept   POST /issues/{id}/dismiss
GET  /approvals                 POST /approvals/{id}/decide
GET  /shipments/{id}/incentives POST /incentives/simulate {shipment_id, fob_value}
POST /shipments/{id}/generate/{doc_type}
GET  /search?q=&buyer=&hs=&doc_type=
GET  /shipments/{id}/timeline
GET  /rules
POST /chat/simulate {client_id, text?, file?}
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
- Existing S1 fields may have null evidence metadata and need review until extraction or confirmation computes it.
- The verified record selects eligible values by CI > PO > SI > PL > SB, then other types. Within a type, newer versions and document IDs take precedence. A conflict stays unverified until a user confirms the selected value.
