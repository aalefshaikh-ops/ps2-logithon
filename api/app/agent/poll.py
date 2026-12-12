"""Poll Twilio when the account cannot configure an inbound webhook."""
import asyncio
import fcntl
import logging
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from .. import models as m
from ..config import settings
from ..db import SessionLocal
from . import channel, twilio
from .handler import handle, twilio_event

log = logging.getLogger(__name__)
INTERVAL = 3
MAX_BACKOFF = 60


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def timestamp(row) -> datetime | None:
    try:
        sent = parsedate_to_datetime(row.get("date_sent") or row.get("date_created") or "")
        return (sent.replace(tzinfo=timezone.utc) if sent.tzinfo is None else sent).astimezone(
            timezone.utc).replace(tzinfo=None)
    except (ValueError, TypeError, OverflowError):
        return None


def save_watermark(value: datetime) -> None:
    with SessionLocal.begin() as db:
        db.merge(m.TwilioPollState(id=1, watermark=value))


def seen(sid: str) -> bool:
    with SessionLocal() as db:
        return db.get(m.WhatsAppReceipt, sid) is not None


def pending_sids() -> list[str]:
    with SessionLocal() as db:
        return list(db.scalars(select(m.Message.wa_message_id)
            .outerjoin(m.WhatsAppDelivery, m.WhatsAppDelivery.wa_message_id == m.Message.wa_message_id)
            .where(m.Message.channel == "whatsapp", m.Message.direction == "out",
                   or_(m.Message.wa_message_id.startswith("SM"), m.Message.wa_message_id.startswith("MM")),
                   m.Message.ts >= utcnow() - timedelta(hours=24),
                   or_(m.WhatsAppDelivery.status.is_(None),
                       m.WhatsAppDelivery.status.in_(("queued", "sent")),
                       (m.WhatsAppDelivery.status == "delivered") & (m.Message.ts >= utcnow() - timedelta(minutes=5))))
            .order_by(m.Message.id.desc()).limit(20)))


async def get(client: httpx.AsyncClient, path: str, **kwargs):
    response = await client.get(path, **kwargs)
    return response.raise_for_status().json()


async def inbound_pages(client: httpx.AsyncClient, watermark: datetime):
    path = twilio.messages_path() + ".json"
    data = await get(client, path, params={"To": settings.twilio_whatsapp_from,
                                          "DateSent>": watermark.date().isoformat(), "PageSize": 20})
    rows = []
    while True:
        page = data["messages"]
        rows.extend(page)
        next_page = data.get("next_page_uri")
        if not next_page or any((sent := timestamp(row)) and sent < watermark for row in page):
            return rows
        url = httpx.URL(next_page)
        if (url.host and str(url.copy_with(path="/", query=None, fragment=None)).rstrip("/") != twilio.API_ORIGIN
                or url.path != path):
            raise ValueError("Unexpected Twilio message page")
        data = await get(client, url.raw_path.decode("ascii"))


async def first_media(client: httpx.AsyncClient, sid: str):
    path = f"{twilio.messages_path()}/{sid}/Media"
    data = await get(client, path + ".json", params={"PageSize": 1})
    media = next(iter(data.get("media_list", [])), {})
    media_sid = media.get("sid", "")
    if not isinstance(media_sid, str) or not twilio.MEDIA_SID.fullmatch(media_sid):
        raise ValueError("Twilio media unavailable")
    return f"{twilio.API_ORIGIN}{path}/{media_sid}", media.get("content_type")


async def poll_inbound(client: httpx.AsyncClient, watermark: datetime, stop: asyncio.Event) -> datetime:
    candidates = []
    for row in await inbound_pages(client, watermark):
        if row.get("direction") != "inbound" or row.get("to") != settings.twilio_whatsapp_from:
            continue
        sent = timestamp(row)
        if sent is None or sent < watermark:
            continue
        event = twilio_event(row.get("from"), row.get("sid"), row.get("body"))
        if event:
            candidates.append((sent, event, row.get("num_media", "0")))
    # Twilio timestamps have second precision. Keep the boundary second eligible and dedupe by SID.
    for sent, event, count in sorted(candidates, key=lambda item: item[0]):
        if stop.is_set():
            break
        if await run_in_threadpool(seen, event.wa_id):
            continue
        if str(count).isdecimal() and int(count):
            try:
                url, mime = await first_media(client, event.wa_id)
            except httpx.HTTPStatusError as error:
                if error.response.status_code not in (400, 404):
                    raise
                url, mime = "", None
            except ValueError:
                url, mime = "", None
            if url:
                event = twilio_event("whatsapp:" + event.phone, event.wa_id, event.body, url, mime)
            else:
                event.kind = "unsupported"
        await handle(event)
        watermark = max(watermark, sent)
        await run_in_threadpool(save_watermark, watermark)
    return watermark


async def poll_delivery(client: httpx.AsyncClient, stop: asyncio.Event) -> None:
    for sid in await run_in_threadpool(pending_sids):
        if stop.is_set():
            break
        if not twilio.MESSAGE_SID.fullmatch(sid):
            continue
        try:
            row = await get(client, f"{twilio.messages_path()}/{sid}.json")
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                continue
            raise
        await run_in_threadpool(channel.record_delivery,
                                [twilio.delivery_receipt(sid, row.get("status"), row.get("error_code"))])


def backoff(error: Exception, previous: int) -> int:
    if isinstance(error, httpx.HTTPStatusError):
        response = error.response
        if response.status_code != 429 and response.status_code < 500:
            return 30
        retry_after = response.headers.get("Retry-After", "")
        if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) < 10:
            return min(MAX_BACKOFF, max(INTERVAL, int(retry_after), previous * 2))
    return min(MAX_BACKOFF, previous * 2)


async def run(stop: asyncio.Event) -> None:
    # The cache survives demo resets. A second API worker cannot acquire the same lock.
    with (settings.cache_dir / ".twilio-poll.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        watermark = utcnow()
        await run_in_threadpool(save_watermark, watermark)
        delay = INTERVAL
        async with httpx.AsyncClient(base_url=twilio.API_ORIGIN, timeout=10, trust_env=False,
                                     auth=(settings.twilio_account_sid, settings.twilio_auth_token)) as client:
            while not stop.is_set():
                try:
                    watermark = await poll_inbound(client, watermark, stop)
                    await poll_delivery(client, stop)
                    delay = INTERVAL
                except (httpx.HTTPError, SQLAlchemyError, TypeError, ValueError, KeyError) as error:
                    delay = backoff(error, delay)
                    reason = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else type(error).__name__
                    log.warning("Twilio poll failed (%s). Retrying in %ss.", reason, delay)
                if not stop.is_set():
                    try:
                        await asyncio.wait_for(stop.wait(), timeout=delay)
                    except TimeoutError:
                        pass
