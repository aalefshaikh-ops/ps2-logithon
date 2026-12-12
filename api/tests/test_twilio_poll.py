import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import fcntl

import httpx
import pytest
from sqlalchemy import select

from app import models as m
from app.agent import handler, poll, twilio
from app.config import settings
from app.db import SessionLocal

START = datetime(2026, 12, 12, 12)
SENDER = "whatsapp:+12025550150"
PHONE = "whatsapp:+12025550151"
ACCOUNT = "AC" + "1" * 32
MEDIA = "ME" + "a" * 32


def sid(value):
    return f"MM{value:032x}"


def row(value, at, *, direction="inbound", count="0"):
    return {"sid": sid(value), "date_sent": format_datetime(at.replace(tzinfo=timezone.utc)),
            "direction": direction, "to": SENDER, "from": PHONE, "body": "status of test shipment",
            "num_media": count}


def test_poll_filters_watermark_and_reuses_handler(db_session, monkeypatch):
    monkeypatch.setattr(settings, "twilio_account_sid", ACCOUNT)
    monkeypatch.setattr(settings, "twilio_whatsapp_from", SENDER)
    monkeypatch.setattr(handler, "_free_text", lambda *args: ("Fixture shipment status", None))
    with SessionLocal.begin() as db:
        client = m.Client(company_id=1, name="Twilio poll fixture", whatsapp_number=PHONE.removeprefix("whatsapp:"))
        db.add(client)
        db.flush()
        ship = m.Shipment(client_id=client.id, ref="TWILIO-POLL-FIXTURE", cargo_type="general")
        db.add(ship)
        db.flush()
        client_id, ship_id = client.id, ship.id
    received = []
    original = handler.handle

    async def reuse(event):
        received.append(event)
        await original(event)

    monkeypatch.setattr(poll, "handle", reuse)
    previous = START - timedelta(seconds=1)
    newer = START + timedelta(seconds=1)
    path = twilio.messages_path() + ".json"

    def reply(request):
        assert request.url.path == path
        assert request.url.params["To"] == SENDER and request.url.params["DateSent>"] == START.date().isoformat()
        assert request.url.params["PageSize"] == "20"
        return httpx.Response(200, json={"messages": [
            row(1, newer, direction="outbound-reply"), row(2, newer), row(3, previous),
        ]})

    async def scenario():
        stop = asyncio.Event()
        async with httpx.AsyncClient(base_url=twilio.API_ORIGIN, transport=httpx.MockTransport(reply)) as client:
            cursor = await poll.poll_inbound(client, START, stop)
            assert cursor == newer
            assert await poll.poll_inbound(client, cursor, stop) == newer

    asyncio.run(scenario())
    assert len(received) == 1 and received[0].wa_id == sid(2)
    with SessionLocal() as db:
        order = list(db.scalars(select(m.Message).where(m.Message.client_id == client_id).order_by(m.Message.id)))
        assert [(r.direction, r.shipment_id) for r in order] == [("in", ship_id), ("out", ship_id)]
        assert db.get(m.WhatsAppReceipt, sid(2))
        assert not db.get(m.WhatsAppReceipt, sid(1)) and not db.get(m.WhatsAppReceipt, sid(3))
        assert db.get(m.TwilioPollState, 1).watermark == newer


def test_poll_resolves_media_subresource(db_session, monkeypatch):
    monkeypatch.setattr(settings, "twilio_account_sid", ACCOUNT)
    monkeypatch.setattr(settings, "twilio_whatsapp_from", SENDER)
    received = []

    async def capture(event):
        received.append(event)

    monkeypatch.setattr(poll, "handle", capture)
    media_path = f"{twilio.messages_path()}/{sid(4)}/Media"

    def reply(request):
        if request.url.path == media_path + ".json":
            return httpx.Response(200, json={"media_list": [{"sid": MEDIA, "content_type": "image/jpeg"}]})
        return httpx.Response(200, json={"messages": [row(4, START, count="1")]})

    async def scenario():
        async with httpx.AsyncClient(base_url=twilio.API_ORIGIN, transport=httpx.MockTransport(reply)) as client:
            await poll.poll_inbound(client, START, asyncio.Event())

    asyncio.run(scenario())
    event, = received
    assert event.kind == "image" and event.media_type == "image/jpeg"
    assert event.media_url == twilio.API_ORIGIN + media_path + "/" + MEDIA


def test_poll_stores_delivery_receipt(db_session, monkeypatch):
    monkeypatch.setattr(poll, "pending_sids", lambda: [sid(5)])
    with SessionLocal.begin() as db:
        db.add(m.Message(client_id=1, channel="whatsapp", direction="out", wa_message_id=sid(5)))

    async def scenario():
        def response(request):
            assert request.url.path.endswith(f"/Messages/{sid(5)}.json")
            return httpx.Response(200, json={"status": "delivered"})

        async with httpx.AsyncClient(base_url=twilio.API_ORIGIN, transport=httpx.MockTransport(response)) as client:
            await poll.poll_delivery(client, asyncio.Event())

    asyncio.run(scenario())
    with SessionLocal() as db:
        assert db.get(m.WhatsAppDelivery, sid(5)).status == "delivered"


def test_startup_replaces_watermark_and_stops_cleanly(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "cache_dir", tmp_path)
    monkeypatch.setattr(poll, "utcnow", lambda: START)
    poll.save_watermark(START - timedelta(days=1))
    calls = []

    async def stop_on_first_tick(client, watermark, stop):
        calls.append(watermark)
        stop.set()
        return watermark

    monkeypatch.setattr(poll, "poll_inbound", stop_on_first_tick)
    asyncio.run(poll.run(asyncio.Event()))
    assert calls == [START]
    with SessionLocal() as db:
        assert db.get(m.TwilioPollState, 1).watermark == START


def test_second_worker_leaves_running_pollers_watermark(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "cache_dir", tmp_path)
    poll.save_watermark(START)
    with (tmp_path / ".twilio-poll.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        asyncio.run(poll.run(asyncio.Event()))
    with SessionLocal() as db:
        assert db.get(m.TwilioPollState, 1).watermark == START


def test_status_command_uses_client_scoped_tool_without_model(db_session, monkeypatch):
    def model_offline():
        raise AssertionError("An exact status command should not call the model")

    monkeypatch.setattr(handler.llm, "get_provider", model_offline)
    result, attachment = handler._free_text(1, 1, "status of SHP-0142")
    assert result.startswith("SHP-0142 is ") and attachment is None
    denied, _ = handler._free_text(1, 1, "status of SHP-0151")
    assert denied == "I cannot find that shipment for your account."


@pytest.mark.parametrize("status,previous,retry_after,expected", [
    (429, 3, "25", 25), (429, 25, "95", 60), (503, 3, "", 6), (503, 48, "", 60), (401, 3, "", 30),
])
def test_backoff(status, previous, retry_after, expected):
    request = httpx.Request("GET", twilio.API_ORIGIN)
    response = httpx.Response(status, headers={"Retry-After": retry_after}, request=request)
    error = httpx.HTTPStatusError("fixture", request=request, response=response)
    assert poll.backoff(error, previous) == expected
