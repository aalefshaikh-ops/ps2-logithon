import hashlib
import hmac
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.agent import channel, handler
from app.config import settings
from app.db import SessionLocal
from app.main import app, wa_app


def test_real_send_stores_meta_message_id(db_session, monkeypatch):
    monkeypatch.setattr(settings, "wa_token", "fixture-only")
    monkeypatch.setattr(settings, "wa_phone_id", "fixture-phone-id")

    def post(url, **kwargs):
        assert url.endswith("/fixture-phone-id/messages")
        assert kwargs["json"]["type"] == "text"
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"messages": [{"id": "wamid.fixture-outbound"}]})

    monkeypatch.setattr(channel.httpx, "post", post)
    with SessionLocal() as db:
        client = db.get(m.Client, 1)
        message = channel.send(db, client, "Demo status.", "status", channel="whatsapp",
                               phone="+12025550142")
        message_id = message.id
    with SessionLocal() as db:
        assert db.get(m.Message, message_id).wa_message_id == "wamid.fixture-outbound"


def test_delivery_receipts_in_chat(db_session, monkeypatch):
    monkeypatch.setattr(settings, "wa_app_secret", "fixture-only")
    webhook = TestClient(wa_app)
    api = TestClient(app)
    failed_id, read_id = "wamid.fixture-failed", "wamid.fixture-read"

    def deliver(statuses, signed=True):
        raw = json.dumps({"entry": [{"changes": [{"value": {"statuses": statuses}}]}]}).encode()
        signature = "sha256=" + hmac.new(b"fixture-only", raw, hashlib.sha256).hexdigest()
        return webhook.post("/whatsapp/webhook", content=raw,
                            headers={"X-Hub-Signature-256": signature if signed else "sha256=wrong"})

    def messages():
        rows = api.get("/clients/1/messages").raise_for_status().json()
        return {row["wa_message_id"]: row for row in rows}

    failed = {"id": failed_id, "status": "failed",
              "errors": [{"code": 131031, "title": "Business Account locked"}]}
    assert deliver([failed], signed=False).status_code == 401
    # A delivery can arrive before Meta's send response supplies the outbound ID.
    assert deliver([failed]).status_code == 200
    with SessionLocal.begin() as db:
        db.add_all([m.Message(client_id=1, channel="whatsapp", direction="out", wa_message_id=wa_id)
                    for wa_id in (failed_id, read_id)])
        db.add(m.Message(client_id=1, channel="simulated", direction="out", body="Fixture simulation"))

    row = messages()[failed_id]
    assert row["channel"] == "whatsapp" and row["delivery_status"] == "failed"
    assert row["delivery_error_code"] == 131031 and row["delivery_error_title"] == "Business Account locked"
    assert messages()[None]["channel"] == "simulated" and messages()[None]["delivery_status"] is None
    assert messages()[read_id]["delivery_status"] is None
    for status in ("sent", "delivered", "read"):
        assert deliver([{"id": read_id, "status": status}]).status_code == 200
        assert messages()[read_id]["delivery_status"] == status
    assert deliver([{"id": wa_id, "status": "sent"} for wa_id in (failed_id, read_id)]).status_code == 200
    assert messages()[failed_id]["delivery_status"] == "failed"
    assert messages()[read_id]["delivery_status"] == "read"


def test_config_reports_whatsapp_mode(monkeypatch):
    with TestClient(app) as api:
        assert api.get("/config").json()["whatsapp_mode"] == "simulator"
        monkeypatch.setattr(settings, "wa_token", "fixture-only")
        monkeypatch.setattr(settings, "wa_phone_id", "fixture-phone-id")
        assert api.get("/config").json()["whatsapp_mode"] == "live"


def test_signed_webhook_and_duplicate(db_session, monkeypatch):
    monkeypatch.setattr(settings, "wa_app_secret", "fixture-only")
    monkeypatch.setattr(settings, "wa_verify_token", "verify-fixture")
    monkeypatch.setattr(settings, "wa_token", "")
    handler._rate.clear()
    with SessionLocal() as db:
        db.get(m.Client, 2).whatsapp_number = "+91 98765 43210"
        db.commit()
    with TestClient(app) as api:
        verify = {"hub.mode": "subscribe", "hub.verify_token": "verify-fixture", "hub.challenge": "abc"}
        assert api.get("/whatsapp/webhook", params=verify).text == "abc"
        assert api.get("/whatsapp/webhook", params=verify | {"hub.verify_token": "wrong"}).status_code == 403

        def deliver(mid, phone, signed=True):
            payload = {"entry": [{"changes": [{"value": {"messages": [
                {"id": mid, "from": phone, "type": "audio", "audio": {"id": "123"}}
            ]}}]}]}
            raw = json.dumps(payload).encode()
            sig = "sha256=" + hmac.new(b"fixture-only", raw, hashlib.sha256).hexdigest()
            return api.post("/whatsapp/webhook", content=raw,
                            headers={"X-Hub-Signature-256": sig if signed else "sha256=wrong"})

        assert deliver("known", "919876543210", False).status_code == 401
        assert deliver("known", "919876543210").status_code == 200
        assert deliver("known", "919876543210").status_code == 200
        assert deliver("unmatched1", "919876543211").status_code == 200
        assert deliver("unmatched2", "919876543211").status_code == 200
        messages = api.get("/clients/2/messages").json()
        assert sum(m["wa_message_id"] == "known" for m in messages) == 1
        assert sum(m["body"] == "Voice notes coming soon, please type." for m in messages) == 1
        assert api.get("/clients/-1/messages").status_code == 404
    with SessionLocal() as db:
        unknown = list(db.scalars(select(m.Message).where(m.Message.client_id == -1)))
        assert len(unknown) == 1 and unknown[0].shipment_id is None and "SHP-" not in unknown[0].body
        assert db.get(m.WhatsAppReceipt, "known")


def test_client_tool_isolation_and_draft_number_guard(db_session):
    with SessionLocal() as db:
        own = db.get(m.Client, 1)
        reply, attachment, draft = handler._run_tool(db, own, db.get(m.Shipment, 1),
            handler.ToolChoice(tool="get_document", args={"ref": "SHP-0151", "doc_type": "CI"}))
        assert reply == "I cannot find that shipment for your account."
        assert attachment is None and not draft
    source = "SHP-0142 has 4 open issues."
    assert handler.draft_answer(SimpleNamespace(chat=lambda _: "SHP-0142 has 987 open issues."), source) == source


@pytest.mark.parametrize(("count", "label"), [(0, "no open issues"), (1, "1 open issue"), (2, "2 open issues")])
def test_status_reply_issue_pluralisation(db_session, monkeypatch, count, label):
    monkeypatch.setattr(handler, "_open", lambda *args: [None] * count)
    with SessionLocal() as db:
        ship = db.get(m.Shipment, 1)
        own = db.get(m.Client, ship.client_id)
        reply, _, _ = handler._run_tool(db, own, ship, handler.ToolChoice(tool="get_status", args={"ref": ship.ref}))
        assert reply.endswith(f"with {label}.")
