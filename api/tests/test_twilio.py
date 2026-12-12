import base64
import hmac
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.agent import channel, routes, twilio
from app.config import settings
from app.db import SessionLocal
from app.llm import service as llm
from app.main import app, wa_app

ORIGIN = "https://sandbox.example"
ACCOUNT = "AC" + "a" * 32
INBOUND = "MM" + "b" * 32
OUTBOUND = "SM" + "c" * 32
PHONE = "+12025550142"
AUTH = "test-auth-token"


@pytest.fixture
def configured(monkeypatch):
    for key, value in {
        "wa_provider": "twilio", "twilio_account_sid": ACCOUNT, "twilio_auth_token": AUTH,
        "twilio_whatsapp_from": "whatsapp:+12025550143", "twilio_webhook_base_url": ORIGIN,
    }.items():
        monkeypatch.setattr(settings, key, value)
    with TestClient(wa_app) as client:
        yield client


def post(client, path, form, *, valid=True):
    signed = ORIGIN + path + "".join(key + value for key, value in sorted(form.items()))
    signature = base64.b64encode(hmac.digest(AUTH.encode(), signed.encode(), "sha1")).decode()
    return client.post(path, data=form, headers={
        "X-Forwarded-Proto": "https", "X-Forwarded-Host": "sandbox.example",
        "X-Twilio-Signature": signature if valid else "bad",
    })


def test_signature_and_parse_inbound(configured, monkeypatch):
    received = []

    async def capture(event):
        received.append(event)

    monkeypatch.setattr(routes, "handle", capture)
    url = "https://api.twilio.com/media/item"
    form = {"From": f"whatsapp:{PHONE}", "MessageSid": INBOUND, "Body": "invoice",
            "NumMedia": "1", "MediaUrl0": url, "MediaContentType0": "image/jpeg"}
    path = "/whatsapp/twilio?source=whatsapp"
    assert post(configured, path, form, valid=False).status_code == 401
    assert not received
    result = post(configured, path, form)
    assert result.status_code == 200 and result.text == "<Response/>"
    assert result.headers["content-type"].startswith("application/xml")
    event, = received
    assert (event.source, event.phone, event.wa_id, event.body) == ("whatsapp", PHONE, INBOUND, "invoice")
    assert (event.media_url, event.media_type, event.kind) == (url, "image/jpeg", "image")
    assert TestClient(app).post("/whatsapp/twilio", data=form).status_code == 404


def test_message_sid_is_idempotent(configured, db_session, monkeypatch):
    sent = []
    monkeypatch.setattr(twilio, "send", lambda *args: sent.append(args) or OUTBOUND)
    with SessionLocal.begin() as db:
        client = m.Client(company_id=1, name="Twilio mock client", whatsapp_number=PHONE)
        db.add(client)
        db.flush()
        client_id = client.id
    form = {"From": f"whatsapp:{PHONE}", "MessageSid": INBOUND, "NumMedia": "1",
            "MediaUrl0": "https://api.twilio.com/media/audio", "MediaContentType0": "audio/ogg"}
    for _ in range(2):
        assert post(configured, "/whatsapp/twilio", form).status_code == 200
    assert len(sent) == 1
    assert sent[0][:2] == (PHONE, "Voice notes coming soon, please type.")
    messages = TestClient(app).get(f"/clients/{client_id}/messages").json()
    assert [(m["direction"], m["channel"], m["wa_message_id"]) for m in messages] == [
        ("in", "whatsapp", INBOUND), ("out", "whatsapp", OUTBOUND),
    ]


def test_signed_invoice_photo_uses_shipment_ingestion(configured, db_session, monkeypatch, samples):
    phone = "+12025550144"
    with SessionLocal.begin() as db:
        client = m.Client(company_id=1, name="Twilio photo fixture", whatsapp_number=phone)
        db.add(client)
        db.flush()
        shipment = m.Shipment(client_id=client.id, ref="TWILIO-PHOTO", cargo_type="general")
        db.add(shipment)
        db.flush()
        shipment_id = shipment.id
    photo = (samples / "Commercial_Invoice_scan.png").read_bytes()
    monkeypatch.setattr(twilio, "download", lambda *args: ("invoice.png", photo))
    monkeypatch.setattr(llm, "classify", lambda *args: (SimpleNamespace(doc_type="CI"), True))
    monkeypatch.setattr(llm, "extract_fields", lambda *args, **kwargs: ({}, True))
    sent = []

    def send(recipient, body, attachment):
        assert recipient == phone and attachment is None
        sent.append(body)
        return "SM" + f"{len(sent):032x}"

    monkeypatch.setattr(twilio, "send", send)
    form = {"From": f"whatsapp:{phone}", "MessageSid": "MM" + "f" * 32, "NumMedia": "1",
            "MediaUrl0": "https://api.twilio.com/media/invoice", "MediaContentType0": "image/png"}
    assert post(configured, "/whatsapp/twilio", form).status_code == 200
    with SessionLocal() as db:
        doc = db.scalar(select(m.Document).where(m.Document.shipment_id == shipment_id))
        assert (doc.doc_type, doc.channel, doc.status) == ("CI", "whatsapp", "extracted")
    assert sent[0] == "Received CI for TWILIO-PHOTO, checking…"
    assert len(sent) == 2 and "Still open for TWILIO-PHOTO" in sent[1]


@pytest.mark.parametrize("url, allowed", [
    ("https://api.twilio.com/media/file", True),
    ("https://media.twiliocdn.com/file", True),
    ("https://api.twilio.com.evil.example/file", False),
    ("https://eviltwiliocdn.com/file", False),
    ("https://api.twilio.com@evil.example/file", False),
    ("https://api.twilio.com:444/file", False),
    ("http://api.twilio.com/file", False),
])
def test_media_host_allowlist(url, allowed):
    assert twilio.media_host(httpx.URL(url)) is allowed


def test_media_download_auth_redirect_and_size(configured, monkeypatch):
    seen = []

    def respond(request):
        seen.append((request.url.host, "authorization" in request.headers))
        if request.url.host == "api.twilio.com":
            return httpx.Response(302, headers={"Location": "https://media.twiliocdn.com/file"})
        return httpx.Response(200, content=b"image")

    make_client = httpx.Client
    monkeypatch.setattr(twilio.httpx, "Client", lambda **kw: make_client(transport=httpx.MockTransport(respond), **kw))
    url = "https://api.twilio.com/media/item"
    assert twilio.download(url, "image/jpeg", 5) == ("whatsapp.jpg", b"image")
    assert seen == [("api.twilio.com", True), ("media.twiliocdn.com", False)]
    with pytest.raises(ValueError, match="upload limit"):
        twilio.download(url, "image/jpeg", 4)
    with pytest.raises(ValueError, match="Unexpected Twilio media host"):
        twilio.download("https://not-twilio.example/item", None, 99)


def test_outbound_payload_and_signed_pdf(configured, db_session, monkeypatch, tmp_path):
    sent_sid = "SM" + "e" * 32
    pdf = tmp_path / "invoice.pdf"
    pdf.write_bytes(b"%PDF fixture")
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    monkeypatch.setattr(twilio, "time", lambda: 1000)
    with SessionLocal.begin() as db:
        doc = m.Document(shipment_id=1, doc_type="CI", channel="generated", source_format="pdf",
                         file_path=str(pdf), sha256="fixture")
        db.add(doc)
        db.flush()
        doc_id = doc.id
    payloads = []

    def send(url, **kwargs):
        assert url == f"https://api.twilio.com/2010-04-01/Accounts/{ACCOUNT}/Messages.json"
        assert kwargs["auth"] == (ACCOUNT, AUTH)
        payloads.append(kwargs["data"])
        return httpx.Response(201, request=httpx.Request("POST", url), json={"sid": sent_sid})

    monkeypatch.setattr(twilio.httpx, "post", send)
    with SessionLocal() as db:
        result = channel.send(db, db.get(m.Client, 1), "Invoice ready.", "tool_reply",
                              channel="whatsapp", phone=PHONE, attachment=db.get(m.Document, doc_id))
        assert result.wa_message_id == sent_sid and result.channel == "whatsapp"
    payload, = payloads
    assert payload["From"] == settings.twilio_whatsapp_from
    assert payload["To"] == f"whatsapp:{PHONE}" and payload["Body"] == "Invoice ready."
    assert payload["StatusCallback"] == ORIGIN + "/whatsapp/twilio/status"
    path = urlsplit(payload["MediaUrl"]).path
    assert configured.head(path).status_code == 200
    assert configured.get(path).content == b"%PDF fixture"
    assert configured.get(path.replace(f"/{doc_id}.", f"/{doc_id + 1}.")).status_code == 404
    monkeypatch.setattr(twilio, "time", lambda: 1600)
    assert configured.get(path).status_code == 404


def test_signed_status_mapping_and_provider(configured, db_session):
    api = TestClient(app)
    config = api.get("/config").json()
    assert config["whatsapp_mode"] == "live" and config["whatsapp_provider"] == "twilio"
    sid = "MM" + "d" * 32
    with SessionLocal.begin() as db:
        db.add(m.Message(client_id=1, channel="whatsapp", direction="out", wa_message_id=sid))
    path = "/whatsapp/twilio/status"
    for received, expected in (("queued", "queued"), ("sent", "sent"), ("undelivered", "failed"),
                               ("delivered", "delivered"), ("read", "read")):
        form = {"MessageSid": sid, "MessageStatus": received}
        if received == "undelivered":
            form["ErrorCode"] = "63015"
        assert post(configured, path, form, valid=False).status_code == 401
        assert post(configured, path, form).status_code == 204
        rows = api.get("/clients/1/messages").json()
        row = next(item for item in rows if item["wa_message_id"] == sid)
        assert row["delivery_status"] == expected
        assert row["delivery_error_code"] == (63015 if expected == "failed" else None)


def test_send_failure_records_twilio_error_code(configured, monkeypatch, db_session):
    from app.agent import channel
    from app import models as m

    def refuse(*_):
        request = httpx.Request("POST", "https://api.twilio.com/x")
        raise httpx.HTTPStatusError("bad", request=request, response=httpx.Response(
            400, request=request, json={"code": 21654, "message": "ContentSid Required"}))

    monkeypatch.setattr(channel.twilio, "send", refuse)
    client = db_session.get(m.Client, 1)
    row = channel.send(db_session, client, "hello", "test", channel="whatsapp", phone=PHONE)
    event = db_session.query(m.AuditEvent).filter_by(action="message.delivery_failed", entity_id=row.id).one()
    assert '"error_code": 21654' in event.after_json
