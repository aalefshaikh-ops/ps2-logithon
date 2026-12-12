# 06 · Implementation Tracker

Status: ⬜ todo · 🟨 in progress · ✅ done · ❌ cut. Update after every block. Agents: update your rows when you finish.

## Soham (/api, /samples)
| ID | Task | Owner | Status | Notes |
|---|---|---|---|---|
| S1 | Scaffold, models, ingest, Ollama + cache, samples, seed | Soham | ✅ | 41 pytest pass; live extract + cache hit verified (see log) |
| S2 | Extraction all formats, classifier, snippet/bbox, fields API | Soham | ⬜ | |
| S3 | Validation engine, compare matrix, issues, cargo docs | Soham | ⬜ | |
| S4 | RoDTEP trace + simulate, priority engine, /queue | Soham | ⬜ | |
| S5 | Fix suggestion, accept, approvals, verified record, audit | Soham | ⬜ | |
| S6 | WhatsApp webhook + agent + simulator fallback | Soham | ⬜ | |
| S7 | Search FTS5, timeline | Soham | ⬜ | |
| S8 | Eval run → docs/EVAL.md | Soham | ⬜ | |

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
- **S2 TODO:** model self-reported confidence was 0.90-1.00 on all 81 values (61 exactly 0.95), so the 0.75 "needs confirmation" threshold never fires. Derive confidence in code (snippet found in source text, normalizer succeeds) instead of trusting the model. Extraction is synchronous; docs/02 wants BackgroundTasks + status polling.
- **S4 risk:** with no documents attached, SHP-0142 may outrank SHP-0151 (all 4 required docs missing), contradicting demo step 1. Seeded deadlines (0142: 18 Dec 18:00, 0151: 20 Dec 18:00) are placeholders. Decide starting state/weights in S4.
- **Sample design:** every doc is generated from one values dict. E1 (FOB) shows on `fob_value` only (SB total_value stays 24,000). E2/E3 are mis-keyed PL totals cells (quantity 46,800 vs 48,000; gross 42,350 vs 43,000). SI omits HS entirely. Packing_List.xlsx and the eml's attachment are byte-identical, so they dedupe to one document. CI pdf and CI scan are the same document in two formats: uploading both makes the second v2.
