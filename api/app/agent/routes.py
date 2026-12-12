"""WhatsApp ingress and employee simulator routes."""
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from sqlalchemy import select

from .. import models as m
from ..config import settings
from ..db import get_db
from ..services import issues
from . import twilio
from .channel import MAX_BYTES, normalize_phone, record_delivery
from .handler import Inbound, handle, request_from_client

router = APIRouter()
webhook = APIRouter()
twilio_webhook = APIRouter()


async def _twilio_form(request: Request):
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Expected a Twilio form")
    form = await request.form()
    proxy_scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",", 1)[0].strip()
    proxy_host = request.headers.get("x-forwarded-host", request.url.netloc).split(",", 1)[0].strip()
    # Pin the signed origin in production. Proxy headers preserve it on HTTPS tunnels.
    origin = twilio.public_origin() or f"{proxy_scheme}://{proxy_host}"
    path = request.scope.get("raw_path", request.url.path.encode()).decode("ascii")
    query = request.scope.get("query_string", b"").decode("ascii")
    url = origin + path + (f"?{query}" if query else "")
    if not twilio.signed_form(url, form, request.headers.get("x-twilio-signature", "")):
        raise HTTPException(401, "Invalid Twilio signature")
    return form


@twilio_webhook.post("/whatsapp/twilio")
async def twilio_inbound(tasks: BackgroundTasks, form=Depends(_twilio_form)):
    if settings.wa_provider != "twilio" or not twilio.credentials():
        raise HTTPException(503, "Twilio WhatsApp is not configured")
    sender, sid = form.get("From", ""), form.get("MessageSid", "")
    phone = normalize_phone(sender.removeprefix("whatsapp:")) if sender.startswith("whatsapp:") else None
    if not phone or not twilio.MESSAGE_SID.fullmatch(sid):
        raise HTTPException(400, "Invalid WhatsApp sender or message ID")
    count = form.get("NumMedia", "0")
    if not re.fullmatch(r"[0-9]{1,2}", count):
        raise HTTPException(400, "Invalid Twilio media count")
    url = form.get("MediaUrl0") if int(count) else None
    mime = form.get("MediaContentType0") if url else None
    kind = "text"
    if url:
        kind = mime.split("/", 1)[0] if mime and mime.startswith(("audio/", "image/")) else "document"
    tasks.add_task(handle, Inbound("whatsapp", phone=phone, wa_id=sid, body=form.get("Body", "")[:4000],
                                   media_url=url, media_type=mime, kind=kind))
    return Response("<Response/>", media_type="application/xml")


@twilio_webhook.post("/whatsapp/twilio/status", status_code=204)
async def twilio_status(tasks: BackgroundTasks, form=Depends(_twilio_form)):
    sid = form.get("MessageSid", "")
    if not twilio.MESSAGE_SID.fullmatch(sid):
        raise HTTPException(400, "Invalid Twilio message ID")
    status = form.get("MessageStatus") or form.get("SmsStatus")
    code = form.get("ErrorCode", "")
    error = {"code": int(code)} if re.fullmatch(r"[0-9]{1,9}", code) else {}
    tasks.add_task(record_delivery, [{"id": sid, "status": "failed" if status == "undelivered" else status,
                                      "errors": [error]}])
    return Response(status_code=204)


@twilio_webhook.api_route("/whatsapp/media/{token}", methods=["GET", "HEAD"])
def twilio_media(token: str, db=Depends(get_db)):
    match = re.fullmatch(r"([0-9]{1,18})\.([0-9]{1,12})\.([0-9a-f]{64})", token)
    if match:
        doc_id, expires, signature = match.groups()
        path = twilio.media_path(db.get(m.Document, int(doc_id)), int(expires), signature)
        if path:
            return FileResponse(path, media_type="application/pdf", filename=path.name.split("_", 1)[-1],
                                headers={"Cache-Control": "private, no-store"})
    raise HTTPException(404, "Media unavailable")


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
