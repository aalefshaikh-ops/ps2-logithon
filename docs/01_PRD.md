# 01 · PRD — ExportAlpha

**Event:** LogiTHON 3.0 finale (Softlink Global), Atharva University Mumbai, 12–13 Dec 2026 · 24h
**Team:** Lies — Soham Shinde (lead), Aalef Shaikh
**Problem statement:** PS02 — AI-Powered Export Documentation & Intelligence Assistant (inside XportPRO)
**Tagline:** From conversation to compliance.

## 1. Problem
MSME exporters type the same shipment data into many documents (PO, invoice, packing list, shipping instructions, shipping bill). Copy errors cause mismatches, delays, compliance issues and under-claimed export incentives. Existing tools store or generate documents; they do not understand them.

## 2. Goal
An assistant inside XportPRO that reads every shipment document in any format, builds one verified shipment record, flags every mismatch and gap, suggests fixes with evidence, shows the ₹ incentive impact of each error, and generates clean documents from verified data.

## 3. Users
- **Export executive** (MSME / forwarder staff): uploads docs, reviews issues, approves fixes.
- **Exporter's client contact**: sends documents over WhatsApp, receives correction requests.
- **Manager**: sees priority queue, approves sensitive changes.

## 4. Core principle
AI reads, extracts, classifies, explains, drafts messages.
Deterministic code validates, compares, calculates money, applies rules.
The LLM never computes amounts and never invents rules or rates.
Runs on local Ollama. Document processing stays on the machine in the simulator. Optional live WhatsApp uses Meta for message and attachment transport.

## 5. Scope — mapped to official PS02 list

| # | PS02 expected solution | ExportAlpha feature | Priority |
|---|---|---|---|
| R1 | Extraction from PDF, Excel, scans, emails | Ingestion for pdf / image / xlsx / csv / eml (+ attachments) | P0 |
| R2 | Identify buyer, seller, product, HS, qty, price, currency, shipment details | Canonical field schema, confidence + source per field | P0 |
| R3 | Compare PO, CI, PL, SI | Cross-document comparison matrix | P0 |
| R4 | Missing info, inconsistent qty / weight / price | Validation engine: mismatch, missing field, missing document | P0 |
| R5 | AI suggestions to correct errors | Suggested fix with cited source; accept / reject; approval for money fields | P0 |
| R6 | Generate export docs from verified data | Generate Commercial Invoice, Packing List, Shipping Bill draft (PDF) | P0 |
| R7 | Repository with search + history | Shipment / document repository, search, version history, past values | P1 |
| HMW | "...including schemes, incentives" | RoDTEP estimate with field → dated rule → arithmetic trace; correction simulator | P0 (edge) |
| Brief | "within XportPRO" | UI styled as XportPRO module; REST API for embedding | P0 |

## 6. Differentiators (added on top of PS)
1. **Incentive impact trace** — every money-relevant mismatch shows ₹ difference, rule version, formula.
2. **Document-aware priority queue** — shipments ranked by missing docs, ₹ exposure, filing deadline, cargo-specific required docs (pharma → drug export licence, chemicals → MSDS). Deterministic, explainable, overrides for missing mandatory docs.
3. **WhatsApp intake agent** — client sends a document through the WhatsApp simulator → extracted → mismatch reply → corrected doc → recheck. Same backend.
4. **Local LLM** — privacy story, works offline once cached.
5. **Human-in-the-loop + append-only audit trail.**

## 7. Out of scope today (roadmap slide only)
Mobile app, CRM, analytics dashboards, Google Workspace integrations, freight quotes, CEPA/EPCG/Drawback calculation, sensor/temperature tracking, trained predictive models, full multi-tenant auth/RLS.

## 8. Success criteria (measured, reported honestly)
- Extraction accuracy on the separate synthetic eval set: 196/208 fields correct (94.23%).
- Planted-error detection: 8/8 by issue key in each format pairing. See [the evaluation](EVAL.md) for false positives and evidence accuracy.
- RoDTEP calculations: unit tests match hand calculation exactly.
- End-to-end demo runs 3× in a row without manual DB edits.
- No fabricated numbers anywhere in UI or pitch. All sample data labelled SYNTHETIC.

## 9. Flagship demo (≈4 min)
1. Queue shows SHP-0151 (pharma, missing licence) above SHP-0142.
2. Client sends the Commercial Invoice PDF through the WhatsApp simulator for SHP-0142. The remaining documents are uploaded on the web.
3. Fields extracted with confidence; click a value → source highlighted.
4. Comparison matrix: FOB 24,000 vs 21,600, qty mismatch, weight mismatch, HS missing.
5. The FOB issue shows ₹47,692.80 on the Shipping Bill and ₹52,992.00 on the Commercial Invoice. The ₹5,299.20 difference contributes to queue priority while the issue is open.
6. The fix cites the Commercial Invoice by document precedence → manager approves → the audit records the decision and the trace updates to ₹52,992.00.
7. WhatsApp agent asks client for corrected packing list → client sends → recheck → issues resolved → priority drops.
8. Generate clean Shipping Bill draft + invoice PDF from verified record.
9. Repository search: "past shipments to this buyer".

The documents are synthetic. The demo applies the seeded DGFT Appendix 4R rate of 2.4% for HS 20079910 with a configured ₹92.00/USD. SHP-0151 returns `withheld` because HS 30049099 has no loaded rule. See [reference data and source limitations](../README.md#reference-data-and-demo-results).
