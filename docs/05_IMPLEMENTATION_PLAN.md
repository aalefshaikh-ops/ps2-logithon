# 05 · Implementation Plan + Work Split

Clock: H0 = 12:45 Sat. Assumed judging ≈ H24. Adjust when the real schedule is announced.
Both build with coding agents. **Ownership rule: Soham's agents only touch /api and /samples. Aalef's agents only touch /web.** Contract = docs/04 API list + /openapi.json. Change the contract only after telling the other person.

## Soham — backend, AI, engines, WhatsApp
| Block | Hours | Work | Done when |
|---|---|---|---|
| S1 | H0–H2 | Prompt 01 scaffold: models, ingestion, Ollama layer + cache, samples, seed, health | upload + extract returns fields; pytest green; pushed |
| S2 | H2–H5 | Extraction quality on all sample formats (pdf, scan, xlsx, eml); doc classifier; bbox/snippet; endpoints for fields + confirm | all 6 sample docs extract with snippets; cache warm locally |
| S3 | H5–H8 | validate.py + compare matrix + issues endpoints; cargo required-docs; unit tests vs samples/EXPECTED.json | all 4 planted errors + pharma missing licence detected |
| S4 | H8–H10 | incentives.py trace + simulate; priority.py + /queue; recompute hooks; tests | ₹47,692.80 before / ₹52,992.00 after FOB approval, a ₹5,299.20 difference. Queue order correct. |
| S5 | H10–H12 | suggest fix + accept + approvals + shipment_field record + audit | F2 works via API |
| — | H12–H14 | **Integration checkpoint 1 with Aalef** + sleep shift 1 (Aalef awake) | full web flow on samples |
| S6 | H14–H17 | WhatsApp: webhook, signature, media download, client match, agent tool loop, outbound; chat/simulate fallback | real phone round-trip OR simulator works |
| S7 | H17–H19 | search (FTS5) + timeline endpoint; generate support data (if Aalef needs) | |
| S8 | H19–H20 | eval run: extraction accuracy + error detection on a separate synthetic eval set → docs/EVAL.md (real numbers) | |
| — | H20–H24 | **Integration checkpoint 2**, bug fixes, demo rehearsal x3, freeze at H22 | |

## Aalef — web app, document generation, pitch
| Block | Hours | Work | Done when |
|---|---|---|---|
| A1 | H0–H2 | Pull scaffold when pushed; until then: design tokens, layout shell, nav, mock data matching docs/04 contract | shell runs on mocks |
| A2 | H2–H5 | S2 Documents tab (upload, list, status polling) + Fields tab with react-pdf viewer + snippet highlight | real upload + click-to-source |
| A3 | H5–H8 | Compare matrix + Issues cards (suggest / accept / approval UI) | works on mocks, then real API |
| A4 | H8–H10 | Queue screen + "why this rank"; Incentives trace card + FOB simulator | |
| A5 | H10–H12 | Approvals screen + Timeline tab | |
| — | H12–H14 | **Integration checkpoint 1**; then Soham sleeps, Aalef continues | |
| A6 | H14–H17 | **Document generation** (/api/app/generate — exception: Aalef owns this folder): reportlab templates CI, PL, SB draft from shipment_field; Generate tab | 3 PDFs from verified record |
| A7 | H17–H19 | Repository screen + Client Chat screen + Rules screen | |
| A8 | H19–H21 | Polish: loading/empty/error states, long values, Ollama-down banner; sleep shift 2 | |
| — | H20–H24 | Final pitch deck (update ExportAlpha deck: PS02 coverage table, architecture, eval numbers, roadmap), demo rehearsal, backup screen recording | |

## Integration checkpoints
- **H5** quick sync: API shapes for documents/fields frozen.
- **H12** full flow on samples end-to-end in web.
- **H20** feature freeze candidates; **H22** hard freeze, only bug fixes.

## Coding-agent prompts (Soham issues to agents, one per block)
01 scaffold (done) · 02 extraction quality + fields API · 03 validation + compare + issues · 04 incentives + priority · 05 fixes + approvals · 06 WhatsApp agent · 07 search + timeline · 08 eval
Web prompts: W1 shell + tokens + mocks · W2 documents + fields viewer · W3 compare + issues · W4 queue + incentives · W5 approvals + timeline · W6 generation · W7 repository + chat + rules · W8 polish

## Cut order if behind
1. Voice notes, Hindi/Marathi (already P2) → 2. Rules screen → 3. Repository version diff (keep search) → 4. Real WhatsApp (use simulator) → 5. Generate only Shipping Bill draft.
Never cut: extraction, compare, issues, RoDTEP trace, one generated doc.
