"""End-to-end demo walkthrough over the HTTP API. WRITES to the demo database, then resets it.

    api/.venv/bin/python api/scripts/demo_walkthrough.py [--keep]

--keep skips the final reset (for debugging). If nothing answers on :8000 the script starts uvicorn itself
and stops only that process when done. A failed step is reported as FAIL; assertions are never relaxed.
"""
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pdfplumber

API_DIR = Path(__file__).resolve().parents[1]
ROOT = API_DIR.parent
BASE = os.getenv("DEMO_API_URL", "http://127.0.0.1:8000")
CORRECTED_SB = ROOT / "samples" / "SHP-0142" / "Corrected" / "Draft_Shipping_Bill.pdf"
ACTOR = "demo-walkthrough"

http = httpx.Client(base_url=BASE, timeout=60)
rows: list[tuple[str, str, str, str, int]] = []
ctx: dict = {}
server: subprocess.Popen | None = None


def log(msg):
    print(f"  · {msg}", flush=True)


def get(path, **kw):
    return http.get(path, **kw).raise_for_status().json()


def post(path, **kw):
    return http.post(path, **kw).raise_for_status().json()


def step(name, expected):
    """Decorator: run fn() -> (actual, ok). Exceptions become FAIL with the error text."""
    def wrap(fn):
        started = time.monotonic()
        try:
            actual, ok = fn()
        except Exception as e:  # noqa: BLE001 - report, never crash the table
            actual, ok = f"{type(e).__name__}: {str(e)[:160]}", False
        ms = round((time.monotonic() - started) * 1000)
        rows.append((name, expected, str(actual), "PASS" if ok else "FAIL", ms))
        print(f"{'PASS' if ok else 'FAIL'}  {name}  [{ms} ms]  {actual}", flush=True)
        return ok
    return wrap


def make(target):
    run = subprocess.run(["make", target], cwd=ROOT, capture_output=True, text=True, timeout=900)
    return run.returncode, (run.stdout + run.stderr)


def ensure_server():
    global server
    try:
        http.get("/health", timeout=3).raise_for_status()
        log("API already running; leaving it running")
        return
    except httpx.HTTPError:
        pass
    log("API not running: starting uvicorn on :8000 (will be stopped at the end)")
    server = subprocess.Popen([str(API_DIR / ".venv/bin/uvicorn"), "app.main:app", "--port", "8000"],
                              cwd=API_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        time.sleep(.5)
        try:
            http.get("/health", timeout=2).raise_for_status()
            return
        except httpx.HTTPError:
            continue
    raise RuntimeError("API did not start")


def reset_and_load():
    code, out = make("reset-demo")
    if code:
        return False, f"make reset-demo failed: {out[-300:]}"
    code, out = make("demo-load")
    if code and "readonly" in out.lower():
        if server is not None:  # only ever restart a server this script started
            log("demo-load hit 'readonly database': restarting the API this script started")
            restart_server()
            code, out = make("demo-load")
        else:
            return False, "demo-load hit 'readonly database' on a server this script does not own; restart it"
    return code == 0, out.strip().splitlines()[-1] if out.strip() else "no output"


def restart_server():
    global server
    server.terminate()
    server.wait(10)
    server = None
    ensure_server()


def issue(sid, field, status="open"):
    return next((i for i in get(f"/shipments/{sid}/issues") if i["field_key"] == field and i["status"] in
                 (("open", "fix_suggested") if status == "open" else (status,))), None)


def fix_money(sid, field, expect_value):
    """suggest -> accept -> approval pending -> approve; returns (summary, ok)."""
    it = issue(sid, field)
    if not it:
        return f"no open {field} issue", False
    s = post(f"/issues/{it['id']}/suggest")
    cited = s["suggestion_document_id"]
    acc = post(f"/issues/{it['id']}/accept", json={"actor": ACTOR})
    if not acc["approval"]:
        return f"{field}: accept returned no approval (money field must need one)", False
    done = post(f"/approvals/{acc['approval']['id']}/decide",
                json={"decision": "approve", "note": "demo walkthrough", "actor": ACTOR})
    ok = (str(s["suggested_value"]) == expect_value and cited is not None and acc["approval"]["status"] == "pending"
          and done["approval"]["status"] == "approved" and done["issue"]["status"] == "resolved")
    return (f"suggested {s['suggested_value']} ({s['suggestion_method']}, cites doc {cited}) -> pending -> "
            f"{done['approval']['status']}; issue {done['issue']['status']}"), ok


def pdf_text(doc_id):
    raw = http.get(f"/documents/{doc_id}/file").raise_for_status().content
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        return raw[:4], "\n".join(p.extract_text() or "" for p in pdf.pages)


def wait_reply(client_id, since, label, timeout=240, at_least=1):
    """Outbound messages after `since`; returns early once `at_least` have arrived, else whatever came."""
    end = time.monotonic() + timeout
    out = []
    while time.monotonic() < end:
        out = [m for m in get(f"/clients/{client_id}/messages", params={"since": since}) if m["direction"] == "out"]
        if len(out) >= at_least:
            break
        time.sleep(1)
    return out


def run():
    t0 = None
    print("== ExportAlpha demo walkthrough ==", flush=True)
    ensure_server()

    @step("1 reset + demo-load", "make reset-demo && make demo-load succeed")
    def _():
        ok, msg = reset_and_load()
        if not ok:
            return msg, False
        shipment = next(row for row in get("/shipments") if row["ref"] == "SHP-0142")
        docs = get(f"/shipments/{shipment['id']}/documents")
        invoices = [doc for doc in docs if doc["doc_type"] == "CI"]
        pdf_preloaded = len(invoices) == 1 and invoices[0]["source_format"] == "pdf"
        return f"SHP-0142: {len(docs)} documents, CI is PDF: {pdf_preloaded}", len(docs) == 5 and pdf_preloaded

    ships = {s["ref"]: s for s in get("/shipments")}
    sid, pharma = ships["SHP-0142"]["id"], ships["SHP-0151"]["id"]
    client_id = ships["SHP-0142"]["client_id"]

    @step("2 queue: SHP-0151 first", "SHP-0151 ranked above SHP-0142")
    def _():
        q = get("/queue")
        ctx["q_before"] = {r["ref"]: r["score"] for r in q}
        return " > ".join(f"{r['ref']} {r['level']} {r['score']}" for r in q), q[0]["ref"] == "SHP-0151"

    @step("3 incentives withheld, 2 candidates", "withheld; candidates ₹52,992.00 and ₹47,692.80")
    def _():
        inc = get(f"/shipments/{sid}/incentives")
        got = sorted(c["result_inr"] for c in inc.get("candidates", []))
        return f"{inc['primary']['status']}; candidates {got}", inc["primary"]["status"] == "withheld" and got == [47692.8, 52992.0]

    @step("4a FOB: suggest→accept→approve", "suggests 24000 citing a doc; approval pending → approved; issue resolved")
    def _():
        return fix_money(sid, "fob_value", "24000")

    @step("4b quantity: suggest→accept→approve", "suggests 48000; approval pending → approved; issue resolved")
    def _():
        return fix_money(sid, "quantity", "48000")

    @step("4c HS (missing on SI): suggest→accept→approve", "suggests 20079910 from another doc; approved")
    def _():
        return fix_money(sid, "hs_code", "20079910")

    @step("5a incentives ok ₹52,992.00", "primary ok, result_inr 52992.0")
    def _():
        p = get(f"/shipments/{sid}/incentives")["primary"]
        return f"{p['status']} {p.get('result_inr')} | {p.get('formula')}", p["status"] == "ok" and p["result_inr"] == 52992.0

    @step("5b simulate 21600", "result 47692.80, delta_inr -5299.20")
    def _():
        s = post("/incentives/simulate", json={"shipment_id": sid, "fob_value": 21600})
        return f"result {s['result_inr']} delta {s['delta_inr']}", s["result_inr"] == 47692.8 and s["delta_inr"] == -5299.2

    @step("6a readiness: CI ready", "CI.ready true")
    def _():
        r = get(f"/shipments/{sid}/generate/readiness")
        ctx["ready"] = {k: (v["ready"], v["blocked"], v["missing"]) for k, v in r.items()}
        return str(ctx["ready"]), r["CI"]["ready"]

    for kind in ("CI", "SB"):
        @step(f"6b generate {kind}", "2xx, %PDF bytes, text contains 24,000.00")
        def _(kind=kind):
            res = http.post(f"/shipments/{sid}/generate/{kind}")
            if res.status_code >= 300:
                return f"HTTP {res.status_code}: {res.text[:200]}", False
            magic, text = pdf_text(res.json()["id"])
            ok = magic == b"%PDF" and "24,000.00" in text
            return f"HTTP {res.status_code} (API_CHANGES documents 201 Created); magic {magic!r}; 24,000.00 in text: {'24,000.00' in text}", ok

    @step("7 gross weight: suggest→accept", "suggests majority 43000 (== EXPECTED.json SB/SI value); applies directly, no approval")
    def _():
        planted = next(e for e in json.loads((ROOT / "samples/EXPECTED.json").read_text())["shipments"]["SHP-0142"]
                       ["planted_errors"] if e["field_key"] == "gross_weight_kg")
        vals = list(planted["values"].values())
        correct = max(set(vals), key=vals.count)
        it = issue(sid, "gross_weight_kg")
        if not it:
            return "no open gross_weight_kg issue", False
        s = post(f"/issues/{it['id']}/suggest")
        acc = post(f"/issues/{it['id']}/accept", json={"actor": ACTOR})
        return (f"suggested {s['suggested_value']} (expected {correct}; {s['suggestion_reason'][:70]}); "
                f"approval={acc['approval']}; issue {acc['issue']['status']}"), \
            float(s["suggested_value"]) == float(correct) and acc["approval"] is None and acc["issue"]["status"] == "resolved"

    @step("7b equivalent CI upload keeps decisions", "CI scan extracted; prior issue IDs and approvals unchanged")
    def _():
        path = f"/shipments/{sid}"
        before = {row["id"]: row["status"] for row in get(f"{path}/issues")}
        keys = {"fob_value", "quantity", "gross_weight_kg", "hs_code"}

        def approved():
            return {row["field_key"]: row["value"] for row in get(f"{path}/record")
                    if row["field_key"] in keys and row["status"] == "approved"}

        expected = approved()
        scan = ROOT / "samples/SHP-0142/Commercial_Invoice_scan.png"
        with scan.open("rb") as file:
            result = post(f"{path}/documents", files={"file": (scan.name, file, "image/png")})
        did = result["document"]["id"]
        for _ in range(240):
            doc = get(f"/documents/{did}")
            if doc["status"] in {"extracted", "failed"}:
                break
            time.sleep(1)
        after = {row["id"]: row["status"] for row in get(f"{path}/issues")}
        found = approved()
        return (f"{doc['doc_type']} {doc['status']}; {len(before)} → {len(after)} issues; "
                f"{len(found)} approved"), (doc["status"] == "extracted" and doc["doc_type"] == "CI"
                                          and before == after and len(expected) == 4 and found == expected)

    @step("8 queue: SHP-0142 score drops", "SHP-0142 score lower than at step 2")
    def _():
        after = {r["ref"]: r["score"] for r in get("/queue")}
        return f"SHP-0142 {ctx['q_before']['SHP-0142']} → {after['SHP-0142']}; SHP-0151 {ctx['q_before']['SHP-0151']} → {after['SHP-0151']}", \
            after["SHP-0142"] < ctx["q_before"]["SHP-0142"]

    @step("9a chat: send corrected SB", "agent replies with text (receipt, then the check summary)")
    def _():
        since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 1))
        with CORRECTED_SB.open("rb") as f:
            r = http.post("/chat/simulate", data={"client_id": str(client_id), "text": "Corrected shipping bill"},
                          files={"file": (CORRECTED_SB.name, f, "application/pdf")})
        r.raise_for_status()
        out = wait_reply(client_id, since, None, timeout=240, at_least=2)
        ctx["last_ts"] = out[-1]["ts"] if out else since
        return (f"{len(out)} replies; last: {out[-1]['body'][:150]!r}" if out else "no reply within 240 s"), bool(out)

    @step("9b chat: 'what is pending?'", "agent replies with text")
    def _():
        post("/chat/simulate", data={"client_id": str(client_id), "text": "what is pending?"})
        out = wait_reply(client_id, ctx["last_ts"], None, timeout=180)
        return (f"{out[-1]['body'][:160]!r}" if out else "no reply within 180 s"), bool(out)

    @step("10a search buyer", "> 0 results")
    def _():
        buyer = next((r["value"] for r in get(f"/shipments/{sid}/record") if r["field_key"] == "buyer_name"), None)
        res = get("/search", params={"q": buyer})
        return f"q={buyer!r}: {len(res)} results", bool(buyer) and len(res) > 0

    @step("10b GET /rules", "200 with rodtep rule + cargo requirements")
    def _():
        r = http.get("/rules")
        body = r.json() if r.status_code == 200 else {}
        return f"HTTP {r.status_code}; {len(body.get('rodtep', []))} rule(s), {len(body.get('cargo_requirements', []))} requirements", \
            r.status_code == 200 and bool(body.get("rodtep")) and bool(body.get("cargo_requirements"))


def table():
    w = [max(len(r[i]) for r in rows + [("step", "expected", "actual", "result", 0)]) for i in range(3)]
    w = [min(x, c) for x, c in zip(w, (44, 52, 96))]
    cut = lambda s, n: s if len(s) <= n else s[: n - 1] + "…"
    print("\n" + "step".ljust(w[0]), "expected".ljust(w[1]), "actual".ljust(w[2]), "result", "ms", sep=" | ")
    print("-" * (sum(w) + 30))
    for name, exp, act, res, ms in rows:
        print(cut(name, w[0]).ljust(w[0]), cut(exp, w[1]).ljust(w[1]), cut(act, w[2]).ljust(w[2]), res.ljust(6), ms, sep=" | ")
    failed = [r for r in rows if r[3] == "FAIL"]
    print(f"\n{len(rows) - len(failed)}/{len(rows)} PASS" + (f"; FAILED: {', '.join(r[0] for r in failed)}" if failed else ""))
    return not failed


if __name__ == "__main__":
    keep = "--keep" in sys.argv
    ok = False
    try:
        run()
    finally:
        if not keep:
            print("\n== final reset: restoring demo start state ==", flush=True)
            final_ok, msg = reset_and_load()
            if final_ok:
                inc = get(f"/shipments/{next(s['id'] for s in get('/shipments') if s['ref'] == 'SHP-0142')}/incentives")
                clean = inc["primary"]["status"] == "withheld" and len(inc.get("candidates", [])) == 2
                rows.append(("11 final reset", "start state: FOB conflict open (withheld, 2 candidates)",
                             f"{inc['primary']['status']}, {len(inc.get('candidates', []))} candidates", "PASS" if clean else "FAIL", 0))
            else:
                rows.append(("11 final reset", "clean start state", msg, "FAIL", 0))
        ok = table()
        if server is not None:
            server.terminate()
    sys.exit(0 if ok else 1)
