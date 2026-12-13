# ExportAlpha — LogiTHON 3.0 (PS02)

**From conversation to compliance.** ExportAlpha is an AI export-document assistant for Softlink Global’s XportPRO. It reads shipment documents, shows the evidence behind each finding, and routes corrections through human review. Export desks can see which shipments need attention, trace how a correction affects RoDTEP, and generate clean documents from the shipment record.

## Guardrails

- Ollama extracts, classifies, and explains. Deterministic code validates fields, calculates money and incentives, and ranks shipments.
- Code constrains AI fix suggestions to an existing candidate value and its source document. Fix selection checks for a strict majority first, then applies document precedence when there is no majority. Code explains both decisions.
- Accepting a fix to FOB value, total value, unit price, quantity, currency, or HS code requires human approval. Editing or confirming an extracted source field is a separate audited review step.
- Unconfirmed extractions with a populated source value and confidence below 0.75 need review. Format or arithmetic failures cap confidence at 0.74. Ambiguous numeric parses cap it at 0.5.
- RoDTEP returns `withheld` when required inputs or reference data are missing, or an open issue affects a calculation input. FOB candidates are scenario estimates.
- Extracted values link to source evidence where available: a PDF highlight, cell reference, or text snippet.
- Generated documents and documents classified as `OTHER` are excluded from validation. Open mismatches and missing-field findings on rendered fields block normal generation. Forced PDFs are watermarked drafts.
- WhatsApp replies to document checks use templates. Free-text questions can use only whitelisted tools scoped to the sender’s shipments. Live webhooks require a valid signature.
- With local Ollama and simulated WhatsApp, document processing stays on the machine. Optional live WhatsApp uses Meta to transport messages and attachments.

## Validation rules

The comparison uses the latest version of each document type and compares its fields once extraction is ready. The main types are Purchase Order (PO), Commercial Invoice (CI), Packing List (PL), Shipping Instructions (SI), and Shipping Bill (SB), including drafts.

| Field or check | Rule |
| --- | --- |
| Buyer and seller names, consignee, buyer address, ports | Fuzzy token-set similarity ≥90/100 after normalizing case and punctuation. |
| HS code | Format check requires eight digits. Compare exact codes. A mismatch between valid codes sharing the first six digits is medium severity. |
| Quantity and package count | Exact normalized numeric match. |
| Unit price, total value, and FOB value | Difference ≤0.5% of the larger absolute value in each pair. Skip money comparisons when document currencies disagree. |
| Net and gross weight | Difference ≤1% of the larger absolute value in each pair. |
| Currency and Incoterm | Exact normalized match. |
| In-document arithmetic | When the inputs pass format checks, total must be within 0.5% of quantity × unit price, and net weight must be ≤ gross weight. Failures lower confidence. |
| Required fields | Check the required-field map for each extracted document type. An absent optional field raises no missing-field issue. |
| Required documents | The seeded general, pharma, chemicals, and food profiles require PO, CI, PL, and SI. Pharma also requires a Drug Export Licence, chemicals an MSDS, and food a Health Certificate. |

## Reference data and demo results

- **₹92.00 per USD** is the demo’s Customs valuation rate for exported goods. Published trade tables report it under ICEGATE ERAM rate set 34/2026, effective 4 December 2026 and in force on 12 December. CBIC publishes exchange rates through ICEGATE ERAM. The separately numbered Gazette notification 34/2026-Customs (N.T.) amends courier clearance regulations. [CBIC publication process](https://chennaicustoms.gov.in/wp-content/uploads/2024/08/I0CBIC10002591050_1722862401935-1.pdf) · [Published rate table](https://msmehta.in/customs-exchange-rate/) · [Rate history](https://abcargo.in/customs-duty-calculator/) · [Courier notification scope](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2247313&lang=1&reg=3)
- **RoDTEP 2.4% for HS 20079910** comes from DGFT Appendix 4R, Notification 32/2024-25 dated 30 September 2024, effective 10 October 2024. The appendix lists a ₹2.30/kg value cap, which the demo omits. [Appendix 4R, entry 1371](https://old.epch.in/policies/Appendix4R-wef-10th-October-2024.pdf#page=33)
- **50% reduction for chapters above 24.** The demo halves the applicable rate and any configured cap from 23 February through 22 March 2026. The reduction ends on 23 March, when DGFT restored the rates and caps. [DGFT reduction and chapter exemption](https://apeda.gov.in/dgft-notifications) · [Restoration corrigendum](https://apeda.gov.in/hindi/sites/default/files/dgft_notifications/Notification_66.pdf#page=2)

For SHP-0142, the Shipping Bill’s USD 21,600 FOB gives a candidate estimate of **₹47,692.80**. Approving the Commercial Invoice’s USD 24,000 FOB yields an estimate of **₹52,992.00**, an estimated difference of **₹5,299.20**. The primary estimate stays withheld while a calculation input has an open issue or the basis for an applicable cap is missing. SHP-0151 returns `withheld` because no rate is loaded for HS 30049099.

Verify the applicable rules and rates on [dgft.gov.in](https://www.dgft.gov.in/) and [cbic.gov.in](https://www.cbic.gov.in/) before filing.

## Measured results

- Backend tests **183 passed**. Scripted demo walkthrough **19/19 steps passed**.
- **94.23% field accuracy on a synthetic set (4 shipments, 12 documents, 208 fields)** and **8/8 planted errors detected** by issue key in each format pairing. The [evaluation report](docs/EVAL.md) includes evidence accuracy and false-positive counts.

## Known limitations

- The sample documents and evaluation data are synthetic.
- The demo loads one HS rate and uses a fixed FX snapshot. The seeded HS rule omits its per-unit value cap.
- Meta WhatsApp inbound is live-verified. Meta account lock `131031` blocks outbound delivery pending business verification. The document correction loop works in the simulator.
- The Twilio trial Sandbox uses three-second polling when the account exposes no inbound webhook setting. The poller starts at the current time. The handset needs to join the Sandbox and open a messaging session.
- Photos lack a text layer. The vision evidence score is fixed at 0.5, while the overall confidence can vary with the other checks.

## Setup (macOS, Apple Silicon)

Run these from the repository root. Use the defaults for the demo. If `.env` or `api/.env` overrides `USD_INR`, set it to `92.00` or remove that override to reproduce the amounts above.

```sh
make setup
npm --prefix web ci
make seed
ollama serve
```

In another terminal, run `ollama pull qwen3.5:9b` if the model is absent. Before presenting, warm the model once (`ollama run qwen3.5:9b "hi"`) so the first chat reply is not slow. The sample files are checked in and `make demo-load` uses them directly.

## Run

| Command | What |
| --- | --- |
| `make api` | Start FastAPI at http://localhost:8000. Open `/docs` for the OpenAPI UI. |
| `make web` | Start Next.js at http://localhost:3000. Set `NEXT_PUBLIC_USE_MOCKS=false` for the live API. |
| `make test` | Run pytest without a live Ollama server. |
| `make reset-demo` | Restore the seeded demo and keep `api/cache` warm. See [Demo reset](#demo-reset). |
| `make demo-load` | Upload and extract the sample documents through the running API. |
| `api/.venv/bin/python api/scripts/demo_walkthrough.py` | Run the end-to-end walkthrough over HTTP. It writes demo data and then resets it. Use `--keep` to retain the result. |

## Try it

Run `make reset-demo` and `make demo-load` with the API running. Open the queue and select SHP-0142. In **Fields**, select the invoice FOB to see its source highlight. In **Issues**, accept the FOB suggestion, approve it from **Approvals**, then open **Incentives** to inspect the updated trace.

With the default `AUTO_EXTRACT=true`, uploads start extraction in the background. Poll `GET /documents/{id}` for status. Use `POST /documents/{id}/extract` to retry a failed extraction.

## LLM model

The default is the local vision model `qwen3.5:9b` on Ollama. The provider can fall back to JSON in the prompt if schema mode is unavailable, then validates the response with Pydantic. Cached results are stored in `api/cache` and can be reused with Ollama offline. An uncached job that cannot reach Ollama reports a failed extraction with a retry message.

## Web

The typed Next.js client uses `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`). Use `NEXT_PUBLIC_USE_MOCKS=true` for offline mock screens. To route requests through the same-origin proxy, set `NEXT_PUBLIC_API_URL=/api` and `API_PROXY_TARGET`. See [web/.env.example](web/.env.example).

## Layout
`api/app` models · fields (canonical keys) · llm/ (provider, cache, service) · ingest/ (pdf, image,
xlsx/csv, eml, normalize) · documents.py (upload/dedupe/versioning/extract) · main.py (routes) ·
seed.py. `samples/generate.py` builds every document and `EXPECTED.json` from one values dict.

### Reset and load the demo

Run `make reset-demo` to recreate the local demo database (safe while the API is
running, see "Demo reset" below), clear uploaded files, and seed the synthetic history. SHP-0142 and SHP-0151 start
with no documents. The Ollama cache stays in `api/cache`.

With Ollama and the API running, run `make demo-load`. It uploads
the original samples for both shipments and waits for extraction to complete.
It keeps the PDF as the active SHP-0142 invoice. The invoice scan remains available for a manual upload.
It reuses cached results and leaves the sample files as they are. Set
`DEMO_API_URL` if the API uses a port other than 8000.

### WhatsApp intake

The simulator needs no credentials. Post a document or text to `/chat/simulate`
and poll `/clients/{id}/messages`. Simulator sends stay local, even when Meta
credentials are configured.

For the Meta test number, set `WA_TOKEN`, `WA_PHONE_ID`, `WA_VERIFY_TOKEN`, and
`WA_APP_SECRET` in the ignored `api/.env`. Set `DEMO_CLIENT_WHATSAPP` to the
allowed test recipient’s E.164 number and run `make reset-demo` if you want the
demo database to seed that number for Konkan Agro. Restart both apps after changing
their settings. Keep the full API on port 8000 and start the webhook-only app separately:

```sh
cd api
.venv/bin/uvicorn app.main:wa_app --host 127.0.0.1 --port 8001 --no-access-log
```

Run `ngrok http 127.0.0.1:8001 --inspect=false` in a separate terminal. In Meta's
webhook configuration, set the callback to the ngrok HTTPS URL followed by
`/whatsapp/webhook`, verify it with the same token, and subscribe to `messages`.
Confirm the app is also subscribed to the test WhatsApp Business Account. The public
tunnel serves only the webhook app. [Meta webhook setup](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/receivingMessages/) · [Meta account subscriptions](https://developers.facebook.com/docs/graph-api/reference/whats-app-business-account/subscribed_apps)

For the Twilio trial Sandbox, set `WA_PROVIDER=twilio` and leave `TWILIO_INBOUND_MODE=poll`
in the ignored `api/.env` along with the Twilio account settings. The full API polls
inbound messages and outbound receipts. The webhook-only app can still receive status
callbacks and serve signed attachment links. Use `TWILIO_INBOUND_MODE=webhook` when your
Twilio account can configure an inbound webhook.

A real free-form proactive request requires an inbound WhatsApp message within
the previous 24 hours. The demo records a simulated request outside that window.
[Meta message templates](https://developers.facebook.com/docs/whatsapp/business-management-api/message-templates/)

## Demo reset
Never delete `api/data/app.db` while the API runs: the server keeps the deleted file open and every write then fails
with "attempt to write a readonly database". `make reset-demo` therefore asks the running server to reset itself
(`POST /admin/reset-demo`: drop and recreate tables, reseed, clear uploads). The endpoint only exists when
`DEMO_MODE=true` (default), accepts local callers only, and answers 409 while a document is being extracted.
Set `DEMO_MODE=false` for any shared deployment.
