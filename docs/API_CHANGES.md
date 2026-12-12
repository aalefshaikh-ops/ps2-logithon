# S2 API changes for the Fields tab

- `POST /shipments/{id}/documents` returns the existing upload payload. With `AUTO_EXTRACT=true`, new uploads and their attachments return in `extracting` status and classify in the background unless a type was supplied.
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
