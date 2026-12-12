# S2 API changes for the Fields tab

- `POST /shipments/{id}/documents` returns `{document, duplicate, attachments}`. Uploading identical bytes to the same shipment returns the existing document, `duplicate: true`, an empty `attachments` array, and `message: "Already uploaded as <type> v<n>"`. With `AUTO_EXTRACT=true`, new uploads and their attachments return in `extracting` status and classify in the background unless a type was supplied.
- `POST /documents/{id}/extract` returns 202 with `{document, queued}`. Poll the document and fetch fields when its status reaches `extracted`.
- `POST /shipments/{id}/extract-all` returns 202 with `{queued_document_ids}` for documents in `uploaded` status. Extraction runs one document at a time.
- `GET /documents/{id}` returns document metadata with `status`, `progress`, and nullable `error`. Retry failed documents through the individual extraction endpoint.
- `GET /documents/{id}/pages` returns `[{page, width, height}]` with 1-based pages, PDF points or image pixels, and an empty list for spreadsheets and emails. The file route is `GET /documents/{id}/file`.
- `GET /documents/{id}/fields` adds `raw`, `normalized`, `confidence_detail`, `bbox_json`, `source_kind`, and `verified_at`. The existing `raw_value`, `normalized_value`, and `bbox` keys remain available.
- For `source_kind: "pdf_text"`, scale `bbox_json = {page, x0, top, x1, bottom, page_w, page_h}` from top-left PDF coordinates to the rendered page.
- For `source_kind: "vision"`, show the snippet if available. `cell` can show a verified XLSX reference such as `Sheet!B7`. `email_text` can show a body snippet.
- `PATCH /extracted-fields/{id}` accepts `{value?, confirm: true}` and returns the field with `verified_by: "user"`, `verified_at`, and `confidence: 1.0`. It returns 409 while extraction is active.
- `PATCH /documents/{id}` accepts `{doc_type}` and returns document metadata. A changed type queues re-extraction. It returns 409 while extraction is active.
- `GET /shipments/{id}/record` returns rows with `field_key`, `value`, `source_document_id`, `status`, `updated_by`, and `updated_at`.
- Shipments start in `awaiting_documents` and become `open` after the first document upload.


# S3 API changes for Compare, Issues, and Queue

- `GET /documents/{id}/fields` suppresses non-required empty fields. Required empty fields have `needs_confirmation: false`.
- `GET /shipments/{id}/compare` returns `{columns, rows}` for the latest version per document type. Rows carry keyed cells, `status`, and optional `issue_id` and notes.
- `POST /shipments/{id}/validate` revalidates and returns issue rows, including resolved and dismissed history. Uploads, completed extraction, field edits and confirmations, and type overrides also trigger revalidation.
- `GET /shipments/{id}/issues?status=open` lists findings by status. Omitting the filter includes history. `values_json` and `document_ids_json` are arrays. `inr_impact` is null in S3.
- `POST /issues/{id}/dismiss` accepts `{reason}`, audits the reason, and returns the dismissed issue. Revalidation reopens a dismissed issue if its compared values change.
- `POST /issues/{id}/suggest` and `POST /issues/{id}/accept` return 501 with an S5 message.
- `GET /shipments/{id}` adds `counts.open_issues_by_severity`, `counts.missing_documents` (type list), `counts.docs_extracted`, and `counts.docs_total`.
- `GET /shipments` adds integer `open_issues` and `missing_documents` to each shipment.

## S4a incentives

- `GET /shipments/{id}/incentives` returns `{primary: {status, inputs, fx, rule, formula, result_inr, reason?}, candidates?: [trace]}`. An unresolved FOB conflict withholds the primary result and lists candidate traces.
- `POST /incentives/simulate` accepts `{shipment_id, fob_value}` and returns a trace without writing to the shipment.
- `GET /shipments/{id}/issues` can include `inr_impact` for FOB or qualifying total-value mismatches.

## S4b priority

- `GET /queue` returns active shipments ordered by descending score, with `{id, ref, score, level, factors: [{key, label, value, weight, contribution, detail}], override, next_action, responsible, escalate_by, open_issues, open_issues_by_severity, exposure_inr, missing_documents, ...shipment}`.
- `GET /shipments/{id}/priority-history` returns newest-first `[{id, ts, actor, before, after}]` audit entries.

## S5 fixes and approvals

- `POST /issues/{id}/suggest` returns the updated issue with `{status: "fix_suggested", suggested_value, suggestion_document_id, suggestion_reason, suggestion_method: "llm" | "rule", ...issue}`.
- `POST /issues/{id}/accept` accepts `{value?, actor}` and returns `{issue, approval}`. Money-affecting fields return a pending approval. Other fields resolve immediately with `approval: null`.
- `GET /approvals?status=pending` returns approval rows such as `[{id, issue_id, field_key, before_value, after_value, source_document_id, inr_impact, status, requested_by, decided_by, decided_at, note}]`.
- `POST /approvals/{id}/decide` accepts `{decision: "approve" | "reject", note, actor}` and returns `{issue, approval}`.

## Document generation

- `GET /shipments/{id}/generate/readiness` returns `{CI: {ready, fields: [{field_key, value, status, source_document, issue_ids}], missing, blocked}, PL: {...}, SB: {...}}`.
- `POST /shipments/{id}/generate/{doc_type}` returns 201 with document metadata or 409 with `{detail: {missing, blocked}}`. Use `?force=true` for a draft stamped with unverified fields. The saved file is available through the existing document file endpoint.

## S7 repository, reference and timeline

- `GET /search?q=&buyer=&hs=&doc_type=&limit=` returns `[{type: "document" | "shipment", shipment_ref, document_id, doc_type, version, snippet, created_at}]`. Search highlights are escaped HTML with `<mark>`.
- `GET /shipments/{id}/reference` returns `{buyer_name, shipments: [{shipment_ref, created_at, hs_code, unit_price, currency, incoterm}], flags: [{field_key, current_value, typical_value}]}`.
- `GET /documents/{id}/versions` returns version rows with `supersedes_id` and `changed_fields: [{field_key, before, after}]`.
- `GET /shipments/{id}/timeline` returns newest-first `[{type: "audit" | "message", id, ts, title, ...event}]`.

## S6 WhatsApp intake

- `GET /whatsapp/webhook` verifies the Meta subscription and echoes the challenge. `POST /whatsapp/webhook` verifies the raw-body HMAC, acknowledges valid batches, and processes unique message IDs in the background.
- `POST /chat/simulate` takes multipart `client_id`, optional `text`, and optional `file`. It returns 202 `{accepted, channel: "simulated"}`. Poll the client message feed for replies.
- `GET /clients/{id}/messages?since=` returns chronological message rows with direction, channel, shipment, optional attachment document ID, and UTC timestamp.
- `GET /notifications` returns newest-first export desk escalations.
- `POST /issues/{id}/request-from-client` sends or simulates a template request and returns the outbound message.

## Gap fixes (rules, client names, timeline diffs, simulate delta, demo reset)

- `GET /rules` returns `{rodtep: [RuleVersion rows], rules: <same list, alias the web reads>, cargo_requirements: [{cargo_type, required_doc_type, regulatory}]}`.
- `GET /queue`, `GET /shipments` and `GET /shipments/{id}` items now include `client_name` next to `client_id`.
- `GET /shipments/{id}/timeline` events add `summary` (always set, e.g. "FOB value: 21,600.00 → 24,000.00 (approved by user)") and `before` / `after` (parsed JSON or null, file paths removed).
- `POST /incentives/simulate` adds `delta_inr` (simulated minus current primary result, 2 dp) and returns null when either trace is withheld.
- `POST /admin/reset-demo` resets the running server to the seeded state (loopback callers only, needs `DEMO_MODE=true`, default true; 409 while an extraction runs). `make reset-demo` calls it when the API is up.


## Reference data (official values; documents stay synthetic)

- **FX:** USD/INR 92.00, CBIC Notification No. 34/2026-Customs (N.T.), export rate, w.e.f. 04-12-2026. `GET /config` returns it as `usd_inr_note`; incentive traces carry it as `fx.note` (no longer "illustrative").
- **RoDTEP rule, HS 20079910:** 2.4% (Appendix 4R, DTA), effective 2024-10-10, DGFT Appendix 4R, Notification 32/2024-25 dated 30.09.2024. Value cap is not modelled (`cap_per_unit` null); verify on dgft.gov.in.
- **50% cap:** for HS chapter above 24 and calculation date on or after 2026-02-23, rate and per-unit cap are halved (DGFT notification dated 23-02-2026; chapters 1-24 exempt). The trace rule shows the effective rate and the note "50% cap applied (DGFT 23-02-2026)".
- SHP-0151 (30049099) has no rule on purpose and stays withheld ("No matching RoDTEP rule").
- New SHP-0142 numbers: ₹52,992.00 at FOB 24,000 USD, ₹47,692.80 at 21,600, difference ₹5,299.20. Existing databases need `make reset-demo` to pick up the new rule.
