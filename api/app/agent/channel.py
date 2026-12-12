"""WhatsApp transport and shared outbound message log."""
import logging
import mimetypes
import re
from pathlib import Path

import httpx
from sqlalchemy import case
from sqlalchemy.dialects.sqlite import insert

from .. import audit
from .. import models as m
from ..config import settings
from ..db import SessionLocal
from . import twilio

log = logging.getLogger(__name__)
GRAPH = "https://graph.facebook.com/v21.0"
MAX_BYTES = 20 * 1024 * 1024
DELIVERY_ORDER = {"queued": 1, "sent": 2, "failed": 3, "delivered": 4, "read": 5}


def normalize_phone(value: str | None) -> str | None:
    compact = re.sub(r"[\s().-]", "", value or "")
    digits = compact[1:] if compact.startswith("+") else compact.removeprefix("00")
    return f"+{digits}" if re.fullmatch(r"[1-9][0-9]{6,14}", digits) else None


def credentials() -> bool:
    return twilio.credentials() if settings.wa_provider == "twilio" else meta_credentials()


def meta_credentials() -> bool:
    return bool(settings.wa_token and settings.wa_phone_id)


def record_delivery(receipts: list[dict]) -> None:
    with SessionLocal.begin() as db:
        for receipt in receipts:
            wa_id, status = receipt.get("id"), receipt.get("status")
            if (not isinstance(wa_id, str) or not wa_id or len(wa_id) > 512
                    or not isinstance(status, str) or status not in DELIVERY_ORDER):
                continue
            errors = receipt.get("errors")
            error = next((item for item in errors if isinstance(item, dict)), {}) if isinstance(errors, list) else {}
            code, title = error.get("code"), error.get("title")
            stmt = insert(m.WhatsAppDelivery).values(
                wa_message_id=wa_id, status=status,
                error_code=code if status == "failed" and type(code) is int and 0 < code < 10**9 else None,
                error_title=title[:200] if status == "failed" and isinstance(title, str) else None,
            )
            # Receipts can precede the send response or be retried out of order.
            db.execute(stmt.on_conflict_do_update(
                index_elements=[m.WhatsAppDelivery.wa_message_id],
                set_={key: getattr(stmt.excluded, key) for key in ("status", "error_code", "error_title")},
                where=case(DELIVERY_ORDER, value=m.WhatsAppDelivery.status, else_=0) < DELIVERY_ORDER[status],
            ))


def _headers():
    return {"Authorization": f"Bearer {settings.wa_token}"}


def _real_send(phone, text, attachment):
    endpoint = f"{GRAPH}/{settings.wa_phone_id}"
    payload = {"messaging_product": "whatsapp", "to": phone.lstrip("+"),
               "type": "text", "text": {"body": text}}
    if attachment:
        path = Path(attachment.file_path)
        name = path.name.split("_", 1)[-1]
        with path.open("rb") as file:
            media = httpx.post(f"{endpoint}/media", headers=_headers(), timeout=30,
                               data={"messaging_product": "whatsapp"},
                               files={"file": (name, file, "application/pdf")}).raise_for_status().json()
        payload.update(type="document", document={"id": media["id"], "filename": name, "caption": text})
        del payload["text"]
    response = httpx.post(f"{endpoint}/messages", headers=_headers(), json=payload, timeout=15)
    return response.raise_for_status().json()["messages"][0]["id"]


def send(db, client, text, kind, *, channel, shipment_id=None, attachment=None, phone=None):
    phone = phone or normalize_phone(client.whatsapp_number)
    real = channel == "whatsapp" and credentials() and phone is not None
    send_twilio = real and settings.wa_provider == "twilio"
    limit = 1600 if send_twilio else 4000
    text = text if len(text) <= limit else text[:limit - 1] + "…"
    row = m.Message(client_id=client.id, shipment_id=shipment_id, direction="out",
                    channel="whatsapp" if real else "simulated", body=text,
                    attachment_document_id=attachment.id if attachment else None)
    db.add(row)
    db.flush()
    audit.log(db, "system:chat", "message.send", "message", row.id, None,
              {"kind": kind, "shipment_id": shipment_id, "channel": row.channel})
    db.commit()
    if real:
        try:
            row.wa_message_id = (twilio.send if send_twilio else _real_send)(phone, text, attachment)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, OSError) as exc:
            detail = {"kind": kind, "error_type": type(exc).__name__}
            if isinstance(exc, httpx.HTTPStatusError):
                try:  # Twilio/Meta error code only; never the body or credentials
                    detail["error_code"] = exc.response.json().get("code")
                except ValueError:
                    pass
                detail["http_status"] = exc.response.status_code
            log.warning("WhatsApp send failed: %s", detail)
            audit.log(db, "system:chat", "message.delivery_failed", "message", row.id, None, detail)
        db.commit()
    return row


def download(media_id: str, filename: str | None):
    if not meta_credentials() or not re.fullmatch(r"[0-9]{1,40}", media_id):
        raise ValueError("Invalid WhatsApp media reference")
    metadata = httpx.get(f"{GRAPH}/{media_id}", headers=_headers(), timeout=15).raise_for_status().json()
    url = httpx.URL(metadata["url"])
    if url.scheme != "https" or not (url.host == "lookaside.fbsbx.com" or url.host == "lookaside.facebook.com"):
        raise ValueError("Unexpected Meta media host")
    data = bytearray()
    with httpx.stream("GET", url, headers=_headers(), timeout=30) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError("Media exceeds the upload limit")
    mime = metadata.get("mime_type", "").split(";")[0]
    extension = ".jpg" if mime == "image/jpeg" else mimetypes.guess_extension(mime) or ""
    return filename or f"whatsapp-{media_id}{extension}", bytes(data)
