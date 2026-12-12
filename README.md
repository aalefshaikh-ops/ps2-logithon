# ExportAlpha — LogiTHON 3.0 (PS02)

AI export-documentation assistant for XportPRO. The LLM reads and extracts; deterministic Python
validates and calculates money. See `docs/01_PRD.md` … `docs/07_RULES_GUARDRAILS.md`.

All sample documents are **SYNTHETIC**. The 0.45 % RoDTEP rate and ₹84/USD are **illustrative scenario
values**, not current rates.

## Setup (macOS, Apple Silicon)
```
cp .env.example .env          # optional; defaults work
make setup                    # python3.11 venv in api/.venv + dependencies
make samples                  # generate samples/ (already committed; only to regenerate)
make seed                     # create api/data/app.db + seed data
ollama serve                  # separate terminal; model: see OLLAMA_MODEL in .env.example
```

## Run
| Command | What |
|---|---|
| `make api` | FastAPI on :8000 (`/docs` = OpenAPI UI) |
| `make web` | `npm --prefix web run dev` → http://localhost:3000 (run `npm --prefix web install` once) |
| `make test` | pytest (no live Ollama needed) |
| `make reset-demo` | restore the seeded start state. **Keeps `api/cache`** so the demo stays warm. API up: calls `POST /admin/reset-demo` (safe while the server runs). API down: deletes the DB file and re-seeds |
| `make demo-load` | upload the sample documents through the running API (use after `reset-demo`) |
| `api/.venv/bin/python api/scripts/demo_walkthrough.py` | scripted end-to-end walkthrough over HTTP; writes, then resets (`--keep` skips the reset) |

## Try it
```
curl -s localhost:8000/health
curl -F file=@samples/SHP-0142/Commercial_Invoice.pdf localhost:8000/shipments/1/documents
curl -X POST localhost:8000/documents/1/extract     # cold: runs the model
curl -X POST localhost:8000/documents/1/extract     # warm: "cache_hit": true, no LLM call
```

## LLM model
Default `OLLAMA_MODEL=qwen3.5:9b` (vision, already pulled locally). Ollama 0.40.6 rejects the JSON-schema
`format` parameter for this model ("structured output is unavailable"), so the provider detects that
once and falls back to JSON-in-the-prompt; every reply is still validated with Pydantic (one retry, then
confidence 0.2). Requests send `think:false`, `temperature:0`. `qwen2.5vl:7b` / `qwen3-vl:8b` also work
if pulled (`OLLAMA_MODEL=...`).

Cache: `api/cache/<sha256(file)+model+PROMPT_VERSION+task>.json`. Bump `PROMPT_VERSION` in
`api/app/llm/prompts.py` whenever a prompt changes. With Ollama off, cached documents still extract;
uncached ones return HTTP 503.

## Web
Next.js (App Router, TypeScript, Tailwind). The typed client is `web/lib/api.ts`; the base URL comes from
`NEXT_PUBLIC_API_URL` (default `http://localhost:8000`). To go through the same-origin proxy instead (when
the browser cannot reach `:8000`), set `NEXT_PUBLIC_API_URL=/api` and `API_PROXY_TARGET` — see
`web/.env.example`. Only Shipments reads live data; the other nav items are placeholders.

## Layout
`api/app` models · fields (canonical keys) · llm/ (provider, cache, service) · ingest/ (pdf, image,
xlsx/csv, eml, normalize) · documents.py (upload/dedupe/versioning/extract) · main.py (routes) ·
seed.py. `samples/generate.py` builds every document and `EXPECTED.json` from one values dict.

## Known limits (S1)
- `POST /documents/{id}/extract` is synchronous (~30–40 s cold per document, ~15 ms cached).
- No validation / compare / incentives / priority / approvals / WhatsApp yet (S3+).
- Gemini provider is a stub.

### Reset and load the demo

Run `make reset-demo` to recreate the local demo database (safe while the API is
running, see "Demo reset" below), clear uploaded files, and seed the synthetic history. SHP-0142 and SHP-0151 start
with no documents. The Ollama cache stays in `api/cache`.

With Ollama and the API running, run `make demo-load`. It uploads
the original samples for both shipments and waits for extraction to complete.
It reuses cached results and leaves the sample files as they are. Set
`DEMO_API_URL` if the API uses a port other than 8000.

### WhatsApp intake

The simulator needs no credentials. Post a document or text to `/chat/simulate`
and poll `/clients/{id}/messages`. Simulator sends stay local, even when Meta
credentials are configured.

For the Meta test number, set `WA_TOKEN`, `WA_PHONE_ID`, `WA_VERIFY_TOKEN`, and
`WA_APP_SECRET` in the ignored root `.env`. Give the corresponding client an E.164
WhatsApp number in the seeded database. With the ordinary API stopped, start
the webhook-only app on port 8000:

```sh
cd api
.venv/bin/uvicorn app.main:wa_app --port 8000
```

In a separate terminal run `ngrok http 8000`. In Meta's WhatsApp configuration,
set the callback to the ngrok HTTPS URL followed by `/whatsapp/webhook`, enter
the same verify token, verify the callback, and subscribe to the `messages` field
for the test WhatsApp Business Account. Use an allowed test recipient to send
an inbound document. The webhook-only app exposes no employee routes through
the tunnel. [Meta webhook setup](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/receivingMessages/)

A real free-form proactive request requires an inbound WhatsApp message within
the previous 24 hours. The demo records a simulated request outside that window.
[Meta message templates](https://developers.facebook.com/docs/whatsapp/business-management-api/message-templates/)

## Demo reset
Never delete `api/data/app.db` while the API runs: the server keeps the deleted file open and every write then fails
with "attempt to write a readonly database". `make reset-demo` therefore asks the running server to reset itself
(`POST /admin/reset-demo`: drop and recreate tables, reseed, clear uploads). The endpoint only exists when
`DEMO_MODE=true` (default), accepts local callers only, and answers 409 while a document is being extracted.
Set `DEMO_MODE=false` for any shared deployment.
