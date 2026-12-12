# 03 · App Flow

## Navigation (left rail, header "XportPRO / ExportAlpha")
Queue · Shipments · Repository · Approvals · Client Chat · Rules

## Screens

### S1 Queue (home)
Table ranked by priority score. Columns: level chip (P0–P3), ref, client, cargo, deadline, open issues, ₹ exposure, next action.
Row expand → "Why this rank": factor bars + override reason + history.
Click → S2.

### S2 Shipment workspace (main screen) — tabs
1. **Documents** — drop zone (pdf, png/jpg, xlsx/csv, eml). List with doc_type chip (editable), format, channel (web/whatsapp/email), version, status. Extraction progress per doc.
2. **Fields** — left: document viewer; right: extracted fields with confidence. Click field → viewer jumps to page and highlights snippet. Low-confidence fields amber with "Confirm" / edit.
3. **Compare** — matrix: rows = canonical fields, columns = PO / CI / PL / SI / SB. Cells red on mismatch, grey "—" on missing. Click cell → source.
4. **Issues** — cards: kind, field, values per doc, severity, ₹ impact. Buttons: "Suggest fix" → shows a proposed value, its source, and the reason for the selection → Accept / Reject / Edit. Money fields → "Send for approval".
5. **Incentives** — RoDTEP trace card: inputs (value + source doc), rule (rate, effective date, source_ref), formula, result. Correction simulator: edit FOB → live recompute, shows delta. Show the configured FX input and dated DGFT rule. See [reference data and source limitations](../README.md#reference-data-and-demo-results).
6. **Generate** — readiness checklist (all required fields verified). Buttons: Commercial Invoice, Packing List, Shipping Bill draft → PDF preview + download.
7. **Timeline** — audit events + messages (web/WhatsApp) in one stream.

### S3 Repository
Search box + filters (buyer, HS, doc type, date). Results: documents and shipments. Document detail shows version history (v1 → v2, diff of changed fields).

### S4 Approvals
Pending money-field changes: before → after, ₹ impact, evidence. Approve / reject with note → audit.

### S5 Client Chat
Fallback WhatsApp simulator + live log of real WhatsApp messages per client. Same agent backend.

### S6 Rules
Read-only table of RuleVersion (scheme, HS prefix, rate, effective dates, source_ref) + cargo → required docs table.

## Core flows

**F1 Upload → verified record**
upload → classify doc_type → extract → normalize → fields shown → user confirms low-confidence → validate → issues → priority recompute.

**F2 Issue → resolution**
issue open → Suggest fix (LLM picks among existing candidate values, cites doc) → accept (non-money) or approval (money) → field value set on shipment record → revalidate → issue resolved → priority recompute → audit.

**F3 WhatsApp intake**
client sends file → webhook → client + shipment matched → document created (channel whatsapp) → F1 → agent replies with summary of issues → if issue needs client action: request_correction message → client sends corrected doc → new version → revalidate → confirmation reply.

**F4 Generate**
all required fields verified → generate PDFs → saved as Documents (channel generated) → downloadable.

## States to design for every list
loading · empty · error (API down / Ollama down → "using cached results" banner) · long values · missing values.
