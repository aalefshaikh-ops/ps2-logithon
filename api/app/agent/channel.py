"""WhatsApp transport and shared outbound message log."""
import mimetypes
import re
from pathlib import Path

import httpx

from .. import audit
from .. import models as m
from ..config import settings

GRAPH = "https://graph.facebook.com/v21.0"
MAX_BYTES = 20 * 1024 * 1024


def normalize_phone(value: str | None) -> str | None:
    compact = re.sub(r"[\s().-]", "", value or "")
    digits = compact[1:] if compact.startswith("+") else compact.removeprefix("00")
    return f"+{digits}" if re.fullmatch(r"[1-9][0-9]{6,14}", digits) else None


def credentials() -> bool:
    return bool(settings.wa_token and settings.wa_phone_id)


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
    text = text if len(text) <= 4000 else text[:3999] + "…"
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
            row.wa_message_id = _real_send(phone, text, attachment)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, OSError) as exc:
            audit.log(db, "system:chat", "message.delivery_failed", "message", row.id, None,
                      {"kind": kind, "error_type": type(exc).__name__})
        db.commit()
    return row


def download(media_id: str, filename: str | None):
    if not credentials() or not re.fullmatch(r"[0-9]{1,40}", media_id):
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
