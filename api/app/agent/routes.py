"""WhatsApp ingress and employee simulator routes."""
import hashlib
import hmac
import json
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy import select

from .. import models as m
from ..config import settings
from ..db import get_db
from ..services import issues
from .channel import MAX_BYTES, normalize_phone, record_delivery
from .handler import Inbound, handle, request_from_client

router = APIRouter()
webhook = APIRouter()


@webhook.get("/whatsapp/webhook", response_class=PlainTextResponse)
def verify(request: Request):
    params = request.query_params
    token = params.get("hub.verify_token", "")
    if (params.get("hub.mode") != "subscribe" or not settings.wa_verify_token
            or not hmac.compare_digest(token.encode(), settings.wa_verify_token.encode())
            or "hub.challenge" not in params):
        raise HTTPException(403, "Webhook verification failed")
    return params["hub.challenge"]


def _changes(payload):
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            yield change.get("value", {})


def _events(changes):
    for value in changes:
        for msg in value.get("messages", []):
            phone = normalize_phone(msg.get("from"))
            kind, wa_id = msg.get("type", "unsupported"), msg.get("id")
            if not phone or not isinstance(wa_id, str) or not wa_id or len(wa_id) > 512:
                continue
            part = msg.get(kind, {})
            yield Inbound("whatsapp", phone=phone, wa_id=wa_id, kind=kind,
                          body=str(part.get("body") or part.get("caption") or "")[:4000],
                          filename=part.get("filename"), media_id=part.get("id")
                          if kind in {"document", "image"} else None)


@webhook.post("/whatsapp/webhook")
async def webhook_messages(request: Request, tasks: BackgroundTasks):
    raw = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    secret = settings.wa_app_secret
    digest = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not secret or not hmac.compare_digest(signature.encode(), digest.encode()):
        raise HTTPException(401, "Invalid webhook signature")
    try:
        changes = list(_changes(json.loads(raw)))
        events = list(_events(changes))
        receipts = [status for change in changes for status in change.get("statuses", [])
                    if isinstance(status, dict)]
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Invalid WhatsApp payload")
    if receipts:
        tasks.add_task(record_delivery, receipts)
    for event in events:
        tasks.add_task(handle, event)
    return {"accepted": len(events)}


@router.post("/chat/simulate", status_code=202)
async def simulate(tasks: BackgroundTasks, client_id: int = Form(...),
                   text: str = Form("", max_length=4000), file: UploadFile | None = File(None), db=Depends(get_db)):
    if client_id <= 0 or not db.get(m.Client, client_id):
        raise HTTPException(404, "Client not found")
    data = await file.read(MAX_BYTES + 1) if file else None
    if data and len(data) > MAX_BYTES:
        raise HTTPException(413, "Attachment exceeds the upload limit")
    if not data and not text.strip():
        raise HTTPException(422, "Provide text or a file")
    tasks.add_task(handle, Inbound("simulated", client_id=client_id, body=text, data=data,
                                  filename=file.filename if file else None, kind="document" if data else "text"))
    return {"accepted": 1, "channel": "simulated"}


def _row(value):
    return {c.name: getattr(value, c.name) for c in value.__table__.columns}


@router.get("/clients/{cid}/messages")
def messages(cid: int, since: datetime | None = None, db=Depends(get_db)):
    if cid <= 0 or not db.get(m.Client, cid):
        raise HTTPException(404, "Client not found")
    rows = (select(m.Message, m.WhatsAppDelivery).outerjoin(
        m.WhatsAppDelivery, (m.WhatsAppDelivery.wa_message_id == m.Message.wa_message_id)
        & (m.Message.channel == "whatsapp") & (m.Message.direction == "out"))
        .where(m.Message.client_id == cid))
    if since:
        since = since.astimezone(timezone.utc).replace(tzinfo=None) if since.tzinfo else since
        rows = rows.where(m.Message.ts > since)
    return [_row(message) | {
        "delivery_status": delivery.status if delivery else None,
        "delivery_error_code": delivery.error_code if delivery else None,
        "delivery_error_title": delivery.error_title if delivery else None,
    } for message, delivery in db.execute(rows.order_by(m.Message.ts, m.Message.id))]


@router.get("/notifications")
def notifications(db=Depends(get_db)):
    return [_row(row) for row in db.scalars(select(m.Notification).order_by(m.Notification.id.desc()))]


@router.post("/issues/{iid}/request-from-client")
def request_issue(iid: int, db=Depends(get_db)):
    issue = db.get(m.Issue, iid)
    if not issue:
        raise HTTPException(404, "Issue not found")
    if issue.status not in issues.OPEN_STATUSES:
        raise HTTPException(409, "Issue is not open")
    return _row(request_from_client(db, issue))


router.include_router(webhook)
