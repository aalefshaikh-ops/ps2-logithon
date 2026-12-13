import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app import models as m
from app.agent import handler
from app.db import SessionLocal
from app.llm import service as llm

NO_STATUS = ("open issue", "is open", "SHP-")


class Scripted:
    """Deterministic provider: first call selects a tool, later calls draft from `draft` (or echo the facts)."""
    name, model = "scripted", "scripted"

    def __init__(self, tool=None, args=None, draft=None, raw=None):
        self.raw = raw if raw is not None else json.dumps({"tool": tool, "args": args or {}})
        self.draft, self.calls = draft, []

    def chat(self, messages):
        self.calls.append(messages[0]["content"])
        if "Select exactly one tool" in messages[0]["content"]:
            return self.raw
        facts = messages[-1]["content"].split("<<<DATA>>>\n", 1)[-1].rsplit("\n<<<END_DATA>>>", 1)[0]
        return self.draft(facts) if self.draft else facts


@pytest.fixture
def ship(db_session):
    """A throwaway Konkan shipment in the start state: FOB conflict, quantity mismatch, a missing document."""
    with SessionLocal() as db:
        s = m.Shipment(ref="SHP-9901", client_id=1, cargo_type="Agro", status="open",
                       filing_deadline=datetime.utcnow() + timedelta(days=2, hours=3, minutes=30))
        db.add(s)
        db.flush()
        quantity = [{"doc_type": "PO", "value": "48000"}, {"doc_type": "CI", "value": "48000"},
                    {"doc_type": "PL", "value": "46800"}, {"doc_type": "SB", "value": "48000"}]
        db.add_all([
            m.Issue(shipment_id=s.id, kind="mismatch", field_key="fob_value", severity="high", status="open",
                    issue_key="t-fob", values_json=json.dumps([{"doc_type": "CI", "value": "24000"},
                                                               {"doc_type": "SB", "value": "21600"}])),
            m.Issue(shipment_id=s.id, kind="mismatch", field_key="quantity", severity="high", status="open",
                    issue_key="t-qty", majority_value="48000", values_json=json.dumps(quantity)),
            m.Issue(shipment_id=s.id, kind="missing_document", required_doc_type="SI", severity="medium",
                    status="open", issue_key="t-si", values_json="[]")])
        db.commit()
        sid = s.id
    yield sid
    with SessionLocal() as db:
        for model in (m.Issue, m.Notification, m.Message):
            for row in db.query(model).filter(model.shipment_id == sid):
                db.delete(row)
        db.query(m.ChatContext).filter(m.ChatContext.shipment_id == sid).delete()
        db.delete(db.get(m.Shipment, sid))
        db.commit()


def ask(monkeypatch, sid, body, provider=None, source=None):
    provider = provider or Scripted("show_menu")
    monkeypatch.setattr(llm, "get_provider", lambda: provider)
    return handler._free_text(1, sid, body, source)[0], provider


@pytest.mark.parametrize("body", ["hi", "Hello!", "hey", "namaste", "thanks", "Thank you", "ok thanks", "👍", "bye"])
def test_small_talk_is_polite_and_skips_the_llm(ship, monkeypatch, body):
    reply, provider = ask(monkeypatch, ship, body)
    assert not provider.calls and not any(word in reply for word in NO_STATUS) and len(reply.splitlines()) <= 2


def test_summary_has_deadline_issue_counts_and_incentive(ship, monkeypatch):
    reply, _ = ask(monkeypatch, ship, "give me a report", Scripted("get_summary", {"ref": "SHP-9901"}))
    assert "3 open (2 high, 1 medium)" in reply and "missing: Shipping Instruction" in reply
    assert "IST (2d 3h left)" in reply and "withheld - FOB conflict between documents (estimate)" in reply
    assert len(reply.splitlines()) <= 4


def test_incentive_is_withheld_with_a_reason(ship, monkeypatch):
    reply, _ = ask(monkeypatch, ship, "how much incentive?", Scripted("get_incentive", {}))
    assert "withheld" in reply and "FOB conflict" in reply and "estimate" in reply


def test_deadline_is_in_ist_with_time_left(ship, monkeypatch):
    reply, _ = ask(monkeypatch, ship, "when is the deadline?", Scripted("get_deadline", {"ref": "SHP-9901"}))
    assert "IST" in reply and "left" in reply
    with SessionLocal() as db:
        due = db.get(m.Shipment, ship).filing_deadline
    assert (due + timedelta(hours=5, minutes=30)).strftime("%d %b %Y, %H:%M") in reply


def test_explain_issue_names_the_values_and_the_odd_document(ship, monkeypatch):
    reply, _ = ask(monkeypatch, ship, "why is quantity wrong", Scripted("explain_issue", {"field": "quantity"}))
    assert "48,000" in reply and "46,800" in reply and "PL" in reply and "Packing List" not in reply.split("\n")[0]
    assert "Most documents say 48,000" in reply


def test_what_to_send_asks_for_the_packing_list_correction(ship, monkeypatch):
    reply, _ = ask(monkeypatch, ship, "what do I need to send", Scripted("what_to_send", {}))
    assert "Correct Packing List" in reply and "should be 48,000" in reply and "it says 46,800" in reply
    assert "Send Shipping Instruction" in reply and len(reply.splitlines()) <= 4


def test_client_cannot_summarise_another_clients_shipment(ship, monkeypatch):
    reply, _ = ask(monkeypatch, ship, "summary of SHP-0151", Scripted("get_summary", {"ref": "SHP-0151"}))
    assert reply == "I cannot find that shipment for your account."
    with SessionLocal() as db:
        for tool in ("get_incentive", "get_deadline", "what_to_send", "explain_issue"):
            out = handler._run_tool(db, db.get(m.Client, 1), db.get(m.Shipment, ship),
                                    handler.ToolChoice(tool=tool, args={"ref": "SHP-0151", "field": "quantity"}))
            assert out[0] == "I cannot find that shipment for your account."


@pytest.mark.parametrize("raw", ['{"tool": "drop_tables", "args": {}}', "garbage", "", '{"tool": "get_summary", "args": 5}'])
def test_unknown_tool_or_garbage_gets_the_menu(ship, monkeypatch, raw):
    reply, _ = ask(monkeypatch, ship, "blah blah", Scripted(raw=raw))
    assert reply == handler.menu("SHP-9901") and "open issue" not in reply


def test_new_tools_skip_rephrasing_in_english_but_not_in_hindi(ship, monkeypatch):
    drafted = Scripted("get_deadline", {}, draft=lambda f: "REPHRASED " + f)
    assert not ask(monkeypatch, ship, "when is the deadline?", drafted)[0].startswith("REPHRASED")
    assert ask(monkeypatch, ship, "अंतिम तारीख कब है?", drafted)[0].startswith("REPHRASED")


def test_draft_that_adds_a_number_or_date_falls_back_to_the_template(ship, monkeypatch):
    for bad in (lambda f: f + " Do it by 17 Dec.", lambda f: f + " That is 999 items.", lambda f: f + " Due tomorrow."):
        reply, _ = ask(monkeypatch, ship, "when is the deadline?",
                       Scripted("get_status", {"ref": "SHP-9901"}, draft=bad))
        assert reply == "SHP-9901 is open with 3 open issues."
    good, _ = ask(monkeypatch, ship, "when is the deadline?",
                  Scripted("get_status", {}, draft=lambda f: "Heads up: " + f))
    assert good.startswith("Heads up: ")


def test_date_guard_on_a_dated_reply_in_hindi(ship, monkeypatch):
    bad = Scripted("get_deadline", {}, draft=lambda f: f.replace("IST", "IST, 17 Dec"))
    reply, _ = ask(monkeypatch, ship, "अंतिम तारीख कब है?", bad)
    assert reply.startswith("SHP-9901 filing deadline: ") and "17 Dec" not in reply


def test_date_guard_unit():
    assert handler._dates("Due 16 Dec, maybe tomorrow") == {"dec", "tomorrow"}
    source = "SHP-1 deadline: 16 Dec 2026, 12:57 IST (2d 3h left)."
    assert handler.draft_answer(SimpleNamespace(chat=lambda _: "SHP-1 is due 16 Jan 2026, 12:57 IST (2d 3h left)."), source) == source


def test_follow_up_reuses_the_last_named_shipment(ship, monkeypatch):
    with SessionLocal() as db:
        other = db.query(m.Shipment).filter_by(client_id=1, ref="SHP-0142").one()
    reply, _ = ask(monkeypatch, ship, "deadline of SHP-0142?", Scripted("get_deadline", {"ref": "SHP-0142"}), "simulated")
    with SessionLocal() as db:
        context = db.get(m.ChatContext, (1, "simulated"))
        assert context and context.shipment_id == other.id
        db.delete(context)
        db.commit()


def test_one_shot_commands_still_work_without_the_llm(ship, monkeypatch):
    reply, provider = ask(monkeypatch, ship, "status of SHP-9901")
    assert reply == "SHP-9901 is open with 3 open issues." and not provider.calls
