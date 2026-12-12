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
Runs on local LLM (Ollama) → exporter data stays on the machine.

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
3. **WhatsApp intake agent** — client sends doc on WhatsApp → extracted → mismatch reply → corrected doc → recheck. Same backend.
4. **Local LLM** — privacy story, works offline once cached.
5. **Human-in-the-loop + append-only audit trail.**

## 7. Out of scope today (roadmap slide only)
Mobile app, CRM, analytics dashboards, Google Workspace integrations, freight quotes, CEPA/EPCG/Drawback calculation, sensor/temperature tracking, trained predictive models, full multi-tenant auth/RLS.

## 8. Success criteria (measured, reported honestly)
- Extraction accuracy on synthetic eval set (≈10 docs, ground truth in samples/EXPECTED.json): field-level % correct.
- Planted-error detection: X of 10 caught, false positives counted.
- RoDTEP calculations: unit tests match hand calculation exactly.
- End-to-end demo runs 3× in a row without manual DB edits.
- No fabricated numbers anywhere in UI or pitch. All sample data labelled SYNTHETIC.

## 9. Flagship demo (≈4 min)
1. Queue shows SHP-0151 (pharma, missing licence) above SHP-0142.
2. Client sends Commercial Invoice on WhatsApp for SHP-0142; rest uploaded on web in mixed formats (PDF, scan, xlsx, eml).
3. Fields extracted with confidence; click a value → source highlighted.
4. Comparison matrix: FOB 24,000 vs 21,600, qty mismatch, weight mismatch, HS missing.
5. FOB issue shows RoDTEP ₹8,164.80 vs ₹9,072 (trace: field → rule 0.45% scenario, eff. 23 Mar 2026 → arithmetic). Shipment jumps up the queue.
6. AI suggested fix cites invoice as source → manager approves → audit entry.
7. WhatsApp agent asks client for corrected packing list → client sends → recheck → issues resolved → priority drops.
8. Generate clean Shipping Bill draft + invoice PDF from verified record.
9. Repository search: "past shipments to this buyer".

Sample scenario values: FOB USD 24,000 vs 21,600, ₹84/USD, 0.45% scenario rate. Illustrative, not verified current rates.
