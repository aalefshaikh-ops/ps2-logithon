"""W3-report gaps: /rules, client_name, timeline before/after + summaries, simulate delta, safe demo reset."""
import json
import os
import subprocess
import sys
import textwrap
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import audit
from app import models as m
from app.main import app
from app.services.history import scrub, summarize


@pytest.fixture
def client(db_session):
    with TestClient(app) as c:
        yield c


def _shipment(db, ref, **fields):
    client_id = db.scalar(select(m.Client.id).order_by(m.Client.id))
    ship = m.Shipment(ref=ref, client_id=client_id, cargo_type="general", currency="USD",
                      filing_deadline=datetime(2026, 12, 20, 12), **fields)
    db.add(ship)
    db.flush()
    return ship


def test_rules_endpoint(client):
    body = client.get("/rules").json()
    rule, = [r for r in body["rodtep"] if r["hs_prefix"] == "20079910"]
    assert (rule["scheme"], rule["rate_pct"], rule["effective_from"]) == ("RoDTEP", 2.4, "2024-10-10")
    assert set(rule) == {"id", "scheme", "hs_prefix", "rate_pct", "cap_per_unit", "effective_from",
                         "effective_to", "source_ref", "note"}
    assert rule["source_ref"] == "DGFT Appendix 4R, Notification 32/2024-25 dated 30.09.2024"
    assert "Value cap not modelled" in rule["note"] and rule["cap_per_unit"] is None
    assert body["rules"] == body["rodtep"]  # alias for the web client
    req = {(r["cargo_type"], r["required_doc_type"]): r["regulatory"] for r in body["cargo_requirements"]}
    assert req[("pharma", "DRUG_EXPORT_LICENCE")] is True and req[("general", "CI")] is False


def test_client_name_on_shipments_and_queue(client, db_session):
    names = {c.id: c.name for c in db_session.scalars(select(m.Client))}
    rows = client.get("/shipments").json()
    assert rows and all(r["client_name"] == names[r["client_id"]] for r in rows)
    sid = rows[0]["id"]
    detail = client.get(f"/shipments/{sid}").json()
    assert detail["client_name"] == names[detail["client_id"]]
    queue = client.get("/queue").json()
    assert queue and all(q["client_name"] == names[q["client_id"]] for q in queue)


def test_timeline_before_after_and_summary(client, db_session):
    ship = _shipment(db_session, "TL-1")
    before = {"id": 7, "shipment_id": ship.id, "field_key": "fob_value", "value": "21600", "status": "unverified",
              "file_path": "/Users/x/api/data/uploads/1/secret.pdf"}
    after = {**before, "value": "24000", "status": "approved", "note_path": "/Users/x/api/data/uploads/1/a_CI.pdf"}
    audit.log(db_session, "user", "record.approve", "shipment_field", 7, before, after)
    audit.log(db_session, "user", "approval.decide", "approval", 3, None,
              {"field_key": "fob_value", "before_value": "21600", "after_value": "24000", "status": "approved",
               "note": "checked invoice"})
    audit.log(db_session, "system", "priority_changed", "shipment", ship.id, {"score": None, "level": None},
              {"score": 49.09, "level": "P2"})
    audit.log(db_session, "system", "mystery.action", "shipment", ship.id)
    db_session.commit()
    events = client.get(f"/shipments/{ship.id}/timeline").json()
    by_action = {e["action"]: e for e in events}
    approve = by_action["record.approve"] if "record.approve" in by_action else None
    # record.approve belongs to the shipment through its snapshot's shipment_id
    assert approve and approve["summary"] == "FOB value: 21,600.00 → 24,000.00 (approved by user)"
    assert approve["before"]["value"] == "21600" and approve["after"]["value"] == "24000"
    assert by_action["priority_changed"]["summary"] == "Priority unranked → P2 49.09"
    assert by_action["mystery.action"]["before"] is None and by_action["mystery.action"]["summary"]
    assert all(e["summary"] for e in events)
    blob = json.dumps(events)
    assert "/Users/" not in blob and "file_path" not in blob and "secret.pdf" not in blob


def test_summaries_cover_the_money_flow():
    rec = {"field_key": "fob_value", "before_value": "21600", "after_value": "24000", "status": "pending"}
    assert summarize("approval.request", "user", None, rec) == "Approval requested: FOB value: 21,600.00 → 24,000.00"
    assert summarize("approval.decide", "mgr", rec, {**rec, "status": "rejected", "note": "no"}).startswith(
        "Approval rejected: FOB value: 21,600.00 → 24,000.00 (by mgr)")
    assert summarize("record.upsert", "system", {"field_key": "hs_code", "value": None},
                     {"field_key": "hs_code", "value": "20079910"}) == "HS code set to 20079910 (from extracted documents)"
    assert summarize("record.upsert", "system", {"field_key": "unit_price", "value": "0.5"},
                     {"field_key": "unit_price", "value": "0.50"}).endswith("unchanged (from extracted documents)")
    assert summarize("document.upload", "u", None, {"filename": "a.pdf", "doc_type": "CI", "version": 2}) == \
        "Uploaded a.pdf as CI v2"
    assert summarize("unknown.thing", "u", None, None) is None


def test_scrub_removes_server_paths():
    out = scrub({"file_path": "/a/b.pdf", "x": {"p": "/Users/s/api/data/uploads/1/ab_CI.pdf", "t": "FOB / total",
                                                  "w": "C:\\data\\f.pdf"}, "l": ["/tmp/y.png", "ok"]})
    assert out == {"x": {"p": "ab_CI.pdf", "t": "FOB / total", "w": "f.pdf"}, "l": ["y.png", "ok"]}


def test_simulate_delta(client, db_session):
    def records(ship, **kv):
        db_session.add_all(m.ShipmentField(shipment_id=ship.id, field_key=k, value=v, status="verified")
                           for k, v in kv.items())
        db_session.commit()
    ok = _shipment(db_session, "SIM-OK")
    records(ok, fob_value="24000", currency="USD", hs_code="20079910")
    lower = client.post("/incentives/simulate", json={"shipment_id": ok.id, "fob_value": 21600}).json()
    assert lower["result_inr"] == 47692.8 and lower["delta_inr"] == -5299.2
    same = client.post("/incentives/simulate", json={"shipment_id": ok.id, "fob_value": 24000}).json()
    assert same["delta_inr"] == 0
    higher = client.post("/incentives/simulate", json={"shipment_id": ok.id, "fob_value": 25000.5}).json()
    assert higher["delta_inr"] == 2209.10  # 25000.50*92*2.4% = 55201.104 -> 55201.10 (HALF_UP); minus 52992.00

    withheld = _shipment(db_session, "SIM-WITHHELD")  # no FOB on the record -> current estimate withheld
    records(withheld, currency="USD", hs_code="20079910")
    out = client.post("/incentives/simulate", json={"shipment_id": withheld.id, "fob_value": 21600}).json()
    assert out["status"] == "ok" and out["result_inr"] == 47692.8 and out["delta_inr"] is None

    bad = client.post("/incentives/simulate", json={"shipment_id": ok.id, "fob_value": 0}).json()
    assert bad["status"] == "withheld" and bad["delta_inr"] is None


RESET_SCRIPT = textwrap.dedent('''
    import json, os, sys
    from pathlib import Path
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from app.config import settings
    from app.db import SessionLocal
    from app import models as m
    from app.main import app
    from app.seed import seed
    seed()
    out = {}
    def demo_mapping():
        with SessionLocal() as db:
            clients = {client.name: client.whatsapp_number for client in db.scalars(select(m.Client))}
            return (clients["Konkan Agro Exports"] == "+12025550142"
                    and clients["Sahyadri Pharma"] is None)
    out["mapping_on_seed"] = demo_mapping()
    with TestClient(app) as c:
        refs = lambda: sorted(s["ref"] for s in c.get("/shipments").json())
        out["seeded"] = refs()
        cid = c.get("/shipments").json()[0]["client_id"]
        c.post("/shipments", json={"ref": "SCRATCH-1", "client_id": cid})
        up = Path(settings.upload_dir) / "stale.bin"; up.write_bytes(b"x")
        with SessionLocal() as db:  # a connection opened BEFORE the reset must keep working after it
            before_issue = db.scalar(select(m.Shipment.id))
        out["dirty"] = refs()
        out["forbidden"] = TestClient(app, client=("203.0.113.9", 5)).post("/admin/reset-demo").status_code
        r = c.post("/admin/reset-demo"); out["status"] = r.status_code; out["body"] = r.json()
        out["mapping_after_reset"] = demo_mapping()
        out["after"] = refs(); out["upload_cleared"] = not up.exists()
        w = c.post("/shipments", json={"ref": "AFTER-RESET", "client_id": cid}); out["write_after"] = w.status_code
        out["audit_trigger"] = None
        with SessionLocal() as db:
            out["audit_rows"] = len(db.scalars(select(m.AuditEvent)).all())
            out["fts"] = db.execute(__import__("sqlalchemy").text("select count(*) from doc_fts")).scalar()
    print("RESULT" + json.dumps(out))
''')


def _run_reset(tmp_path, demo_mode="true"):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'r.db'}", "UPLOAD_DIR": str(tmp_path / "up"),
           "CACHE_DIR": str(tmp_path / "cache"), "DEMO_MODE": demo_mode,
           "DEMO_CLIENT_WHATSAPP": "1 (202) 555-0142"}
    return subprocess.run([sys.executable, "-c", RESET_SCRIPT], cwd=Path(__file__).resolve().parents[1], env=env,
                          capture_output=True, text=True, timeout=120)


def test_reset_demo_in_process_is_safe(tmp_path):
    run = _run_reset(tmp_path)
    assert run.returncode == 0, run.stderr[-800:]
    out = json.loads(run.stdout.split("RESULT")[-1])
    assert "SCRATCH-1" in out["dirty"] and "SCRATCH-1" not in out["after"]
    assert out["after"] == out["seeded"] and "SHP-0142" in out["after"] and "SHP-0151" in out["after"]
    assert out["status"] == 200 and out["body"]["status"] == "reset" and out["upload_cleared"]
    assert out["forbidden"] == 403
    assert out["write_after"] == 201  # the "readonly database" failure mode is gone
    assert out["audit_rows"] >= 1 and out["fts"] == 0
    assert out["mapping_on_seed"] and out["mapping_after_reset"]


def test_reset_demo_disabled_outside_demo_mode(tmp_path):
    script = textwrap.dedent('''
        from fastapi.testclient import TestClient
        from app.main import app
        with TestClient(app) as c: print("CODE", c.post("/admin/reset-demo").status_code)''')
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'd.db'}", "UPLOAD_DIR": str(tmp_path / "up"),
           "CACHE_DIR": str(tmp_path / "cache"), "DEMO_MODE": "false"}
    run = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1], env=env,
                         capture_output=True, text=True, timeout=120)
    assert "CODE 404" in run.stdout, run.stderr[-500:]


def test_medium_hs_issue_blocks_ci_and_incentives(client, db_session):
    from io import BytesIO
    import pdfplumber
    from app.fields import REQUIRED_FIELDS

    ship = _shipment(db_session, "TRUST-HS")
    values = {"hs_code": "20079910", "currency": "USD", "fob_value": "24000"}
    db_session.add_all(m.ShipmentField(shipment_id=ship.id, field_key=key, value=values.get(key, "1"),
                                      status="verified") for key in REQUIRED_FIELDS["CI"])
    issue = m.Issue(shipment_id=ship.id, kind="mismatch", field_key="hs_code", severity="medium")
    db_session.add(issue)
    db_session.commit()
    path = f"/shipments/{ship.id}"
    readiness = client.get(f"{path}/generate/readiness").json()["CI"]
    assert not readiness["ready"] and readiness["blocked"] == ["hs_code"]
    assert next(f for f in readiness["fields"] if f["field_key"] == "hs_code")["issue_ids"] == [issue.id]
    assert client.post(f"{path}/generate/CI").status_code == 409
    draft = client.post(f"{path}/generate/CI?force=true").raise_for_status().json()
    pdf = client.get(f"/documents/{draft['id']}/file").raise_for_status().content
    with pdfplumber.open(BytesIO(pdf)) as opened:
        text = opened.pages[0].extract_text()
        assert "CONTAINS UNVERIFIED FIELDS" in text and "verified shipment record" not in text

    primary = client.get(f"{path}/incentives").json()["primary"]
    assert primary["status"] == "withheld" and "HS code" in primary["reason"]
    issue.status = "resolved"
    db_session.commit()
    assert client.get(f"{path}/generate/readiness").json()["CI"]["ready"]
    assert client.get(f"{path}/incentives").json()["primary"]["result_inr"] == 52992.0


@pytest.mark.parametrize(("uqc", "basis"), [(None, "quantity"), ("kg", "net_weight_kg")])
def test_cap_requires_undisputed_basis(client, db_session, uqc, basis):
    from datetime import date

    ship = _shipment(db_session, f"TRUST-CAP-{basis}")
    db_session.add(m.RuleVersion(scheme="RoDTEP", hs_prefix="20079912", rate_pct=2.4,
                                 cap_per_unit=2.3, cap_uqc=uqc, effective_from=date(2024, 10, 10)))
    values = {"hs_code": "20079912", "currency": "USD", "fob_value": "24000",
              "quantity" if uqc else "net_weight_kg": "100"}
    db_session.add_all(m.ShipmentField(shipment_id=ship.id, field_key=key, value=value, status="verified")
                       for key, value in values.items())
    db_session.commit()
    path = f"/shipments/{ship.id}/incentives"
    primary = client.get(path).json()["primary"]
    assert primary["status"] == "withheld" and "per-unit cap" in primary["reason"]

    db_session.add(m.ShipmentField(shipment_id=ship.id, field_key=basis, value="100", status="verified"))
    db_session.commit()
    assert client.get(path).json()["primary"]["result_inr"] == 230.0

    db_session.add(m.Issue(shipment_id=ship.id, kind="mismatch", field_key=basis, severity="medium"))
    db_session.commit()
    assert client.get(path).json()["primary"]["status"] == "withheld"
