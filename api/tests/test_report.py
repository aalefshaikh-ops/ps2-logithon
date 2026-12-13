import json
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app import models as m
from app.agent import handler
from app.db import SessionLocal
from app.llm import service as llm
from app.main import app
from app.services import report
from test_agent_smarter import Scripted, ship  # noqa: F401  (throwaway SHP-9901 in the start state)


def text_for(sid):
    with SessionLocal() as db:
        return report.build_report_text(db, db.get(m.Shipment, sid))


def test_report_has_the_start_state_facts(ship):
    text = text_for(ship)
    for expected in ("SHP-9901", "Konkan Agro Exports", "FOB value", "CI: 24,000", "SB: 21,600", "withheld: FOB conflict",
                     "Quantity", "PO: 48,000", "PL: 46,800", "3 of 4 documents agree", "IST (2d 3h left)",
                     "Missing document: Shipping Instructions", "Estimate only - verify before filing.", "NEXT ACTION"):
        assert expected.lower() in text.lower(), expected
    assert max(len(line) for line in text.splitlines()) <= 80 and text.isascii()


def test_endpoint_is_plain_text_attachment_named_after_the_ref(ship):
    response = TestClient(app).get(f"/shipments/{ship}/report.txt")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/plain")
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="SHP-9901-report-') and disposition.endswith('.txt"')
    assert TestClient(app).get("/shipments/999999/report.txt").status_code == 404


def test_bot_gives_a_link_and_a_client_cannot_ask_for_another_clients_report(ship, monkeypatch):
    def ask(body, tool_args, source=None):
        monkeypatch.setattr(llm, "get_provider", lambda: Scripted("get_report_file", tool_args))
        return handler._free_text(1, ship, body, source)[0]
    assert ask("send me a report", {"ref": "SHP-9901"}) == (
        f"Here is the report for SHP-9901.\nDownload report: /shipments/{ship}/report.txt")
    assert ask("send me a report", {"ref": "SHP-0151"}) == "I cannot find that shipment for your account."
    whatsapp = ask("send me a report", {}, "whatsapp")
    assert whatsapp == (f"Here is the report for SHP-9901.\nDownload report: /shipments/{ship}/report.txt\n"
                        "Report files are available from the export desk.")


def test_generating_a_report_does_not_touch_documents(ship):
    with SessionLocal() as db:
        before = db.query(m.Document).count(), db.query(m.Document).filter_by(shipment_id=ship).count()
    TestClient(app).get(f"/shipments/{ship}/report.txt")
    text_for(ship)
    with SessionLocal() as db:
        assert (db.query(m.Document).count(), db.query(m.Document).filter_by(shipment_id=ship).count()) == before
