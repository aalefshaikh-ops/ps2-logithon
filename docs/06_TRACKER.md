# 06 · Implementation Tracker

Status: ⬜ todo · 🟨 in progress · ✅ done · ❌ cut. Update after every block. Agents: update your rows when you finish.

## Soham (/api, /samples)
| ID | Task | Owner | Status | Notes |
|---|---|---|---|---|
| S1 | Scaffold, models, ingest, Ollama + cache, samples, seed | Soham | ✅ | 41 pytest pass; live extract + cache hit verified (see log) |
| S2 | Code confidence, source locations, background extraction, fields API, verified record | Soham | ✅ | 52 tests passed. All 6 samples extracted in 0.229 s from the warm cache. CI FOB bbox and 22 record rows verified. |
| S3 | Validation engine, compare matrix, issues, cargo docs | Soham | ✅ | 62 tests passed. Live SHP-0142 found 4/4 expected issues with 0 false positives. Corrected SB and PL resolved 3 mismatches. |
| S4 | RoDTEP trace + simulate, priority engine, /queue | Soham | ✅ | Scenario impact ₹907.20, with queue ranking and correction-level tests. (2026-12-12 · superseded by 09) |
| S5 | Fix suggestion, accept, approvals, verified record, audit | Soham | ✅ | Candidate validation, fallbacks, approval and rejection, and stable resolution tested. |
| S6 | WhatsApp webhook + agent + simulator fallback | Soham | ✅ | Live signed inbound verified. Meta account lock `131031` blocks outbound delivery pending business verification. Document correction loop tested in the simulator. |
| S7 | Search FTS5, timeline | Soham | ✅ | Search, reference history, version diffs, timeline, and demo loader tested. |
| S8 | Eval run → docs/EVAL.md | Soham | ✅ | 12 cold docs, 184/208 exact fields. Both comparisons found 8/8 planted issue keys and 4/8 with exact evidence. |
| S9 | Gap fixes: /rules, client_name, timeline diffs, simulate delta, safe demo reset, e2e walkthrough | Soham | ✅ | 94 pytest pass. `api/scripts/demo_walkthrough.py` 18/18 PASS against the live API (chat steps used the real local model path; reply text is from the agent, not scored). `make reset-demo` now resets in-process via `POST /admin/reset-demo`. |

## Aalef (/web, /api/app/generate)
| ID | Task | Owner | Status | Notes |
|---|---|---|---|---|
| A1 | Shell, tokens, nav, mocks | Aalef | ✅ | Shell, tokens, nav done in scaffold; Shipments list wired to GET /shipments with loading/empty/error; Queue/Repository/Approvals/Rules are placeholders. No mocks |
| A2 | Documents tab + fields viewer w/ highlight | Aalef | ⬜ | |
| A3 | Compare matrix + issues UI | Aalef | ⬜ | |
| A4 | Queue + incentives trace + simulator | Aalef | ⬜ | |
| A5 | Approvals + timeline | Aalef | ⬜ | |
| A6 | Doc generation (CI, PL, SB draft) + Generate tab | Aalef | ⬜ | |
| A7 | Repository, Client Chat, Rules screens | Aalef | ⬜ | |
| A8 | Polish states | Aalef | ⬜ | |
| A9 | Pitch deck update + backup recording | Aalef | ⬜ | |

## PS02 coverage check (fill demo evidence before pitch)
| Req | Feature | Status | Demo evidence |
|---|---|---|---|
| R1 multi-format extraction | ingest | ⬜ | |
| R2 entity identification | field schema | ⬜ | |
| R3 PO/CI/PL/SI comparison | compare matrix | ⬜ | |
| R4 missing + inconsistent | validation | ⬜ | |
| R5 AI fix suggestions | suggest/accept | ⬜ | |
| R6 doc generation | generate | ⬜ | |
| R7 repository + search | search | ⬜ | |
| Incentives | RoDTEP trace | ⬜ | |
| Within XportPRO | module UI + API | ⬜ | |

## Checkpoints
| When | What | Status |
|---|---|---|
| H5 | documents/fields API frozen | ⬜ |
| H12 | end-to-end web flow on samples | ⬜ |
| H20 | feature candidates done | ⬜ |
| H22 | hard freeze | ⬜ |
| H23 | 3 clean demo runs | ⬜ |

## Blockers / decisions log
- **S1 model:** qwen3.5:9b (vision) used; qwen2.5vl:7b not pulled. Ollama 0.40.6 rejects `format` schema for it, so provider falls back to JSON-in-prompt + Pydantic validation (`think:false`, temp 0).
- **S1 live check (rough, not the S8 eval):** 4 synthetic docs (scan PNG via vision, xlsx, eml, SB pdf) matched EXPECTED.json on 60/60 fields; the CI pdf was checked by eye only (19 fields), not scored. ~30-38 s per cold extract; cache hit 15 ms with 0 Ollama calls; cached docs still extract with Ollama stopped.
- **S4 risk:** with no documents attached, SHP-0142 may outrank SHP-0151 (all 4 required docs missing), contradicting demo step 1. S2 seeds 0142 at +3 days and 0151 at +20 hours. Decide starting weights in S4.
- **Sample design:** every doc is generated from one values dict. E1 (FOB) shows on `fob_value` only (SB total_value stays 24,000). E2/E3 are mis-keyed PL totals cells (quantity 46,800 vs 48,000; gross 42,350 vs 43,000). SI omits HS entirely. Packing_List.xlsx and the eml's attachment are byte-identical, so they dedupe to one document. CI pdf and CI scan are the same document in two formats: uploading both makes the second v2.
- **S2 live check:** 6/6 extracted. First run had 5 cache hits and one cold PO, completing in 31.976 s. The all-cache run flagged 46 empty fields and 0 populated fields. A temporary copy of the cache with deliberately wrong outputs flagged all 4 planted populated fields (wrong HS length, unsupported seller, inverted net/gross pair). The original samples and existing cache entries were preserved. The sample CI/SB FOB difference appears as an unverified record value.
- **S3 live check:** The first run found 5 issues for 4 expected, including 1 false-positive unit mismatch. The SI model also put the package count in goods quantity. The final rule checks source labels and packaging ratios, and the rerun found all 4 expected issues with 0 false positives. Corrected SB left 3 open findings. Corrected PL left only the missing SI HS code. The empty live SHP-0151 had 5 missing-document issues, including 1 high-severity licence issue. With fixture fields for all five sample documents, SHP-0151 had exactly 1 missing-document issue.
- **S4a decisions:** RoDTEP uses the filing date when present and UTC today otherwise. USD/INR uses the configured scenario rate, and INR uses identity FX. Mixed source amounts remain withheld when an applicable currency has no configured rate. Impact rounds once after subtracting unrounded candidate amounts. (2026-12-12 · superseded by 09 for the FX input)
- **S4b decisions:** Overrides raise the priority level while retaining the weighted score for queue sorting. The missing-documents penalty makes an empty SHP-0142 P2. It is also P2 with the planted issues, then falls to P3 with corrections. The issue-bearing shipment scores above the clean document set.
- **S5 decisions:** Issue resolutions use a hash of normalized values by document type, so an equivalent resubmission preserves the decision. Changed candidates invalidate pending approvals. Source-field corrections retain their S2 endpoint; accepting an issue changes the shipment record through the S5 approval policy.
- **Generation decisions:** Readiness follows the required-field map and blocks on open high issues for those fields. The record may still carry an unverified lower-severity value, whose status appears in PDF provenance. Generated files use normal document versioning and are excluded from validation and record selection.
- **S7 decisions:** Search quotes query tokens for FTS and escapes snippets before inserting highlights. Reference history flags a difference only when the past values have a unique most common value. Demo reset preserves the cache, and the loader uses known sample document types and waits for both shipments.
- **Final live demo:** Reset took 0.259 s. The loader completed in 0.754 s with 11/11 cache hits. SHP-0151 ranked first at reset (84.00, P0 vs 45.00, P2) and after upload (72.00, P0 vs 49.09, P2). The loaded pharma shipment had only the high-severity missing licence. The model suggested CI FOB 24,000 in 1.626 s. Approval produced ₹9,072.00 (2026-12-12 · superseded by 09). CI and SB readiness also required quantity and HS code decisions, so both were approved before generating PDFs without force. Both PDFs had two pages. Buyer search returned 13 results in 0.023 s. The API was stopped after the run, and Ollama still returned HTTP 200.
- **S6 decisions:** Simulation always stays local. A selected shipment and the latest staged attachment are scoped to the client and channel. Unmatched replies have a private system owner and never expose shipment data. One validated tool is allowed per text turn. Attachments and issue replies use the normal extraction queue and reopen existing validations. Real tunnel instructions use a webhook-only app, and out-of-window proactive requests stay simulated.
- **S6 live simulator:** Five starting document types were represented after the original SB upload. The original SB reply arrived in 0.122 s and the corrected SB reply in 0.109 s with warm extraction. The corrected reply confirmed FOB resolution and retained the open HS-code, quantity, and gross-weight issues. Meta credentials were absent, so no live WhatsApp delivery was attempted.
- **2026-12-12 · S6 live WhatsApp:** The webhook was active and the signed inbound status request matched Konkan Agro and SHP-0142. Meta accepted the outbound template and reply, then returned failed delivery receipts for both with account lock `131031`. Business verification remains pending.

- **S8 decisions and results:** The 12-document run used a cold temporary cache and known document types with the production extraction prompt unchanged. PDF + XLSX produced 4 false positives, and scan + XLSX produced 2. Both found all 8 planted issue keys but only 4 with both source values correct. Separator handling accounted for many wrong values, and the confidence threshold still admitted 10 wrong or extra predictions. The full failure log is in [EVAL.md](EVAL.md).

## S6 simulator transcript

**Client upload.** Original `Draft_Shipping_Bill.pdf`.

> Received SB for SHP-0142, checking…

> Still open for SHP-0142:
> HS code: missing on SI — please confirm or send the corrected document.
> quantity: PO says 48000, CI says 48000, PL says 46800, SB says 48000 — please confirm or send the corrected PL.
> FOB value: CI says 24000, SB says 21600 — please confirm or send the corrected document.
> gross weight (kg): PL says 42350, SI says 43000, SB says 43000 — please confirm or send the corrected PL.

**Client upload.** Corrected `Draft_Shipping_Bill.pdf`.

> Received SB for SHP-0142, checking…

> Resolved for SHP-0142: fob value.
> Still open for SHP-0142:
> HS code: missing on SI — please confirm or send the corrected document.
> quantity: PO says 48000, CI says 48000, PL says 46800, SB says 48000 — please confirm or send the corrected PL.
> gross weight (kg): PL says 42350, SI says 43000, SB says 43000 — please confirm or send the corrected PL.
