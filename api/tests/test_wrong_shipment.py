"""Wrong-shipment hold, CONFIRM, same-client move, and short WhatsApp issue replies."""
import json
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.agent import handler
from app.config import settings
from app.db import SessionLocal
from app.documents import sha256_hex
from app.llm import service as llm
from app.main import app
from app.services import issues, wrong_shipment

BASE = {"seller_iec": "0311009331", "seller_name": "Konkan Agro Exports", "buyer_name": "Al Noor Trading LLC",
        "invoice_no": "INV-9331", "po_no": "PO-9331", "hs_code": "20079910", "fob_value": "24000"}


@pytest.fixture
def db(db_session):
    with SessionLocal() as s:
        yield s


def client_id(db, name):
    return db.scalar(select(m.Client.id).where(m.Client.name == name))


def new_shipment(db, ref, client="Konkan Agro Exports"):
    ship = m.Shipment(ref=ref, client_id=client_id(db, client), cargo_type="general")
    db.add(ship)
    db.flush()
    return ship


def add_doc(db, sid, doc_type="CI", version=1, text="", fields=None, **kw):
    doc = m.Document(shipment_id=sid, doc_type=doc_type, source_format="pdf", channel="web",
                     file_path="/nonexistent/x.pdf", sha256=uuid.uuid4().hex, version=version,
                     status="extracted", text_content=text, **kw)
    db.add(doc)
    db.flush()
    for key, value in (BASE if fields is None else fields).items():
        db.add(m.ExtractedField(document_id=doc.id, field_key=key, raw_value=value,
                                normalized_value=value, confidence=1))
    db.flush()
    return doc


def open_checks(db, sid):
    """Open mismatch/wrong_document issues; incomplete test shipments also raise missing_* issues."""
    return list(db.scalars(select(m.Issue).where(
        m.Issue.shipment_id == sid, m.Issue.status != "resolved", m.Issue.kind.in_(("mismatch", "wrong_document")))))


def codes(db, doc):
    info = wrong_shipment.assess(db, doc)
    return info and info["codes"]


def test_flags_when_iec_differs(db):
    ship = new_shipment(db, "SHP-9301")
    add_doc(db, ship.id)
    other = add_doc(db, ship.id, version=2, fields={**BASE, "seller_iec": "0311009999"})
    assert codes(db, other) == ["seller_iec"]
    same = add_doc(db, ship.id, version=3)
    assert codes(db, same) is None
    db.rollback()


def test_flags_when_text_names_another_shipment(db):
    ship = new_shipment(db, "SHP-9302")
    add_doc(db, ship.id)
    wrong = add_doc(db, ship.id, version=2, text="Commercial Invoice\nShipment SHP-9399")
    assert codes(db, wrong) == ["ref"]
    own = add_doc(db, ship.id, version=3, text="Commercial Invoice\nShipment SHP-9302")
    assert codes(db, own) is None
    db.rollback()


def test_flags_three_identity_fields_but_not_two(db):
    ship = new_shipment(db, "SHP-9303")
    add_doc(db, ship.id)
    three = add_doc(db, ship.id, version=2, fields={**BASE, "seller_name": "Pharma Exports Ltd",
                    "buyer_name": "Zed Imports FZE", "po_no": "PO-7777"})
    assert set(codes(db, three)) == {"seller_name", "po_no", "buyer_name"}
    two = add_doc(db, ship.id, version=3, fields={**BASE, "buyer_name": "Zed Imports FZE", "po_no": "PO-7777"})
    assert codes(db, two) is None
    db.rollback()


def test_held_document_is_excluded_from_validation_until_cleared(db):
    ship = new_shipment(db, "SHP-9304")
    add_doc(db, ship.id)
    add_doc(db, ship.id, "SB")
    held = add_doc(db, ship.id, version=2, fields={**BASE, "seller_iec": "0311009999", "fob_value": "18500"})
    wrong_shipment.apply_hold(db, held, wrong_shipment.assess(db, held))
    issues.revalidate(db, ship.id)
    found = open_checks(db, ship.id)
    assert [(i.kind, i.severity) for i in found] == [("wrong_document", "high")]
    assert "IEC" in found[0].note and "0311009999" not in found[0].note
    wrong_shipment.clear_hold(db, held, "user:desk")
    found = open_checks(db, ship.id)
    assert {i.kind for i in found} == {"mismatch"} and found[0].field_key == "fob_value"
    assert db.scalar(select(m.Issue.status).where(m.Issue.kind == "wrong_document",
                                                  m.Issue.shipment_id == ship.id)) == "resolved"
    event = db.scalars(select(m.AuditEvent).where(m.AuditEvent.action == "document.hold_clear",
                                                  m.AuditEvent.entity_id == held.id)).one()
    assert event.actor == "user:desk"
    db.rollback()


@pytest.fixture
def chat(db_session, samples, monkeypatch):
    from app.agent import handler as h
    monkeypatch.setattr(settings, "auto_extract", False)
    manifest = json.loads((samples.parent / "EXPECTED.json").read_text())["shipments"]["SHP-0151"]
    entry = manifest["documents"]["Commercial_Invoice.pdf"]
    monkeypatch.setattr(llm, "classify", lambda *a: (SimpleNamespace(doc_type="CI"), True))
    monkeypatch.setattr(llm, "extract_fields", lambda doc, sha, *a, **k: (
        {key: {"value": v, "confidence": 1, "page": 1, "source_snippet": None}
         for key, v in entry["fields"].items()}, True))
    pdf = (samples.parent / "SHP-0151" / "Commercial_Invoice.pdf").read_bytes()
    h._rate.clear()
    with SessionLocal() as db:  # earlier tests may leave held documents for the same client
        for doc in db.scalars(select(m.Document).where(m.Document.held.is_(True))):
            doc.held = False
        db.commit()
    with TestClient(app) as client:
        yield client, pdf


def outbound(client, sid):
    return [x["body"] for x in client.get("/clients/1/messages").json()
            if x["direction"] == "out" and x["shipment_id"] == sid]


def test_cross_client_invoice_is_held_and_reply_leaks_nothing(chat):
    client, pdf = chat
    with SessionLocal() as db:
        ship = new_shipment(db, "SHP-9305")
        add_doc(db, ship.id, "CI", fields={**BASE, "seller_iec": "0311009305"})
        sid = ship.id
        db.commit()
    client.post("/chat/simulate", data={"client_id": 1, "text": "SHP-9305"})
    assert client.post("/chat/simulate", data={"client_id": 1},
                       files={"file": ("Invoice.pdf", pdf)}).status_code == 202
    reply = outbound(client, sid)[-1]
    assert reply.startswith("This invoice doesn't seem to match SHP-9305")
    assert "Please check you sent the right file, or reply CONFIRM to use it anyway." in reply
    assert len(reply.splitlines()) <= 3
    for secret in ("Sahyadri", "0311000151", "SHP-0151", "Pharma"):
        assert secret not in reply
        assert all(secret not in body for body in outbound(client, sid))
    docs = client.get(f"/shipments/{sid}/documents").json()
    held = next(d for d in docs if d["held"])
    assert held["progress"] == "Held: may belong to a different shipment"
    assert held["hold"]["likely_match"]["same_client"] is False   # desk sees it, client does not
    assert client.post(f"/documents/{held['id']}/move-to-match", json={"actor": "desk"}).status_code == 409
    open_issues = client.get(f"/shipments/{sid}/issues?status=open").json()
    assert [(i["kind"], i["severity"]) for i in open_issues if i["kind"] == "wrong_document"] == [("wrong_document", "high")]
    assert not [i for i in open_issues if i["kind"] == "mismatch"]   # no mismatch flood


def test_client_confirm_clears_hold_within_24_hours(chat):
    client, pdf = chat
    with SessionLocal() as db:
        ship = new_shipment(db, "SHP-9306")
        add_doc(db, ship.id, "CI", fields={**BASE, "seller_iec": "0311009306"})
        sid = ship.id
        db.commit()
    client.post("/chat/simulate", data={"client_id": 1, "text": "SHP-9306"})
    client.post("/chat/simulate", data={"client_id": 1}, files={"file": ("Invoice.pdf", pdf)})
    client.post("/chat/simulate", data={"client_id": 1, "text": "confirm"})
    assert outbound(client, sid)[-1].startswith("Thanks, using it for SHP-9306.")
    with SessionLocal() as db:
        doc = db.scalars(select(m.Document).where(m.Document.shipment_id == sid).order_by(m.Document.id.desc())).first()
        assert doc.held is False
        event = db.scalars(select(m.AuditEvent).where(m.AuditEvent.action == "document.hold_clear",
                                                      m.AuditEvent.entity_id == doc.id)).one()
        assert event.actor == "client:Konkan Agro Exports"
    client.post("/chat/simulate", data={"client_id": 1, "text": "CONFIRM"})
    assert outbound(client, sid)[-1] == "There is nothing waiting for your confirmation."


def test_confirm_after_24_hours_is_ignored(db):
    ship = new_shipment(db, "SHP-9307")
    doc = add_doc(db, ship.id, held=True, hold_json="{}", created_at=datetime.utcnow() - timedelta(hours=25))
    db.commit()
    assert wrong_shipment.pending_for_client(db, ship.client_id) is None or \
        wrong_shipment.pending_for_client(db, ship.client_id).id != doc.id


def test_same_client_match_is_named_and_can_be_moved(db):
    target, match = new_shipment(db, "SHP-9308"), new_shipment(db, "SHP-9309")
    add_doc(db, target.id)
    add_doc(db, match.id, fields={**BASE, "seller_iec": "0311009309", "invoice_no": "INV-9309"})
    moved = add_doc(db, target.id, version=2, text="Invoice for SHP-9309",
                    fields={**BASE, "seller_iec": "0311009309", "invoice_no": "INV-9309"})
    info = wrong_shipment.assess(db, moved)
    assert info["likely_match"]["ref"] == "SHP-9309" and info["likely_match"]["same_client"]
    wrong_shipment.apply_hold(db, moved, info)
    assert wrong_shipment.client_message(db, moved).endswith("It looks like it belongs to SHP-9309.")
    issues.revalidate(db, target.id)
    wrong_shipment.move(db, moved, "user:desk")
    assert (moved.shipment_id, moved.held, moved.version) == (match.id, False, 2)
    assert db.scalar(select(m.Issue.status).where(m.Issue.shipment_id == target.id,
                                                  m.Issue.kind == "wrong_document")) == "resolved"
    assert db.scalars(select(m.AuditEvent).where(m.AuditEvent.action == "document.move",
                                                 m.AuditEvent.entity_id == moved.id)).one().actor == "user:desk"
    db.rollback()


def issue(sid, n, severity="low", kind="mismatch", **kw):
    values = json.dumps([{"doc_type": "CI", "value": str(n * 1000)}, {"doc_type": "SB", "value": str(n * 1000 + 5)}])
    return m.Issue(shipment_id=sid, issue_key=f"k{n}-{uuid.uuid4().hex}", kind=kind, field_key=kw.pop("field", "fob_value"),
                   severity=severity, status="open", values_json=values, **kw)


def test_issue_reply_is_short_high_severity_first_and_all_expands(db):
    ship = new_shipment(db, "SHP-9310")
    db.add_all([issue(ship.id, n, "low") for n in range(1, 9)] + [issue(ship.id, 9, "high", field="quantity")])
    db.commit()
    cid = ship.client_id
    short, _ = handler._free_text(cid, ship.id, "issues SHP-9310")
    lines = short.splitlines()
    assert len(lines) == 1 + 5 + 1
    assert lines[1] == "Quantity: CI 9,000 vs SB 9,005"          # high severity first, compact
    assert lines[-1] == "+4 more. Reply ISSUES ALL for the full list"
    everything, _ = handler._free_text(cid, ship.id, "ISSUES ALL")
    assert len(everything.splitlines()) == 1 + 9 and "more" not in everything
    for n in range(10, 20):
        db.add(issue(ship.id, n))
    db.commit()
    capped, _ = handler._free_text(cid, ship.id, "issues all")
    assert len(capped.splitlines()) == 1 + 15 + 1 and capped.endswith("+4 more - see the portal.")
    other = db.scalar(select(m.Client.id).where(m.Client.name == "Sahyadri Pharma"))
    assert handler._free_text(other, ship.id, "issues SHP-9310")[0] == "I cannot find that shipment for your account."


def test_messages_never_exceed_1000_characters(db):
    ship = new_shipment(db, "SHP-9311")
    long = [{"doc_type": d, "value": f"{d}-" + "x" * 28} for d in ("PO", "CI", "PL", "SI", "SB")]
    rows = [m.Issue(shipment_id=ship.id, kind="mismatch", field_key="buyer_name", severity="high",
                    status="open", values_json=json.dumps(long)) for _ in range(6)]
    text = handler.issue_block(ship.ref, rows)
    assert len(text) <= handler.MAX_CHARS and "ISSUES ALL" in text
    db.commit()
    handler._reply(ship.client_id, "simulated", ship.id, "y" * 2500, "test")
    last = db.scalars(select(m.Message).where(m.Message.shipment_id == ship.id).order_by(m.Message.id.desc())).first()
    assert len(last.body) == 1000


def test_client_wording_names_iec_and_product_and_held_issue_leads(db):
    ship = new_shipment(db, "SHP-9312")
    add_doc(db, ship.id)
    wrong = add_doc(db, ship.id, version=2, fields={**BASE, "seller_iec": "0311009999", "hs_code": "30049099",
                                                    "seller_name": "Pharma Exports Ltd", "invoice_no": "INV-NOBODY-1", "po_no": "PO-NOBODY-1"})
    wrong_shipment.apply_hold(db, wrong, wrong_shipment.assess(db, wrong))
    assert wrong_shipment.client_message(db, wrong) == (
        "This invoice doesn't seem to match SHP-9312 (exporter IEC and product differ). "
        "Please check you sent the right file, or reply CONFIRM to use it anyway.")
    rows = [issue(ship.id, 1, "high"), m.Issue(shipment_id=ship.id, kind="wrong_document", severity="high", status="open")]
    assert handler.issue_block(ship.ref, rows).splitlines()[1].startswith("A document may belong")
    db.rollback()
