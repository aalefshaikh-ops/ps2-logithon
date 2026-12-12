"""Twilio WhatsApp transport, callback authentication, and expiring PDF links."""
import base64
import hmac
import mimetypes
import re
from pathlib import Path
from time import time

import httpx

from ..config import settings

ACCOUNT_SID = re.compile(r"AC[0-9a-fA-F]{32}")
MESSAGE_SID = re.compile(r"(?:SM|MM)[0-9a-fA-F]{32}")
MEDIA_SID = re.compile(r"ME[0-9a-fA-F]{32}")
API_ORIGIN = "https://api.twilio.com"


def messages_path() -> str:
    return f"/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages"


def delivery_receipt(sid: str, status: str | None, code) -> dict:
    error = {"code": int(code)} if re.fullmatch(r"[0-9]{1,9}", str(code)) else {}
    return {"id": sid, "status": "failed" if status == "undelivered" else status, "errors": [error]}


def public_origin() -> str:
    url = httpx.URL(settings.twilio_webhook_base_url)
    if (url.scheme != "https" or not url.host or url.userinfo or url.path != "/"
            or url.query or url.fragment):
        return ""
    return str(url).rstrip("/")


def credentials() -> bool:
    return bool(ACCOUNT_SID.fullmatch(settings.twilio_account_sid) and settings.twilio_auth_token
                and re.fullmatch(r"whatsapp:\+[1-9][0-9]{6,14}", settings.twilio_whatsapp_from)
                and public_origin())


def signed_form(url, form, signature: str) -> bool:
    if not settings.twilio_auth_token or not signature:
        return False
    # Match Twilio's sort order, including distinct values for a repeated name.
    for name in sorted(form):
        for value in sorted(set(form.getlist(name))):
            url += name + value
    digest = hmac.digest(settings.twilio_auth_token.encode(), url.encode(), "sha1")
    return hmac.compare_digest(base64.b64encode(digest), signature.encode())


def _media_signature(document, expires: int) -> str:
    payload = f"whatsapp-media:{document.id}:{document.sha256}:{expires}"
    return hmac.digest(settings.twilio_auth_token.encode(), payload.encode(), "sha256").hex()


def _pdf_path(document) -> Path | None:
    if not document or document.channel != "generated" or document.source_format != "pdf":
        return None
    path = Path(document.file_path).resolve()
    return path if path.is_relative_to(settings.upload_dir.resolve()) and path.is_file() else None


def media_path(document, expires: int, signature: str) -> Path | None:
    if not settings.twilio_auth_token or expires <= time() or not document:
        return None
    if not hmac.compare_digest(_media_signature(document, expires), signature):
        return None
    return _pdf_path(document)


def send(phone: str, body: str, attachment) -> str:
    origin = public_origin()
    data = {"From": settings.twilio_whatsapp_from, "To": f"whatsapp:{phone}", "Body": body,
            "StatusCallback": f"{origin}/whatsapp/twilio/status"}
    if attachment:
        if _pdf_path(attachment) is None:
            raise ValueError("Twilio attachments must be generated PDFs")
        expires = int(time()) + 600
        token = f"{attachment.id}.{expires}.{_media_signature(attachment, expires)}"
        data["MediaUrl"] = f"{origin}/whatsapp/media/{token}"
    endpoint = f"{API_ORIGIN}{messages_path()}.json"
    response = httpx.post(endpoint, data=data, auth=(settings.twilio_account_sid, settings.twilio_auth_token),
                          timeout=15)
    sid = response.raise_for_status().json()["sid"]
    if not isinstance(sid, str) or not MESSAGE_SID.fullmatch(sid):
        raise ValueError("Invalid Twilio message identifier")
    return sid


def media_host(url: httpx.URL) -> bool:
    return (url.scheme == "https" and url.port in (None, 443) and not url.userinfo
            and (url.host == "api.twilio.com" or url.host.endswith(".twiliocdn.com")))


def download(media_url: str, media_type: str | None, max_bytes: int) -> tuple[str, bytes]:
    url = httpx.URL(media_url)
    with httpx.Client(timeout=30) as client:
        for _ in range(4):
            if not media_host(url):
                raise ValueError("Unexpected Twilio media host")
            auth = (settings.twilio_account_sid, settings.twilio_auth_token) if url.host == "api.twilio.com" else None
            with client.stream("GET", url, auth=auth) as response:
                if response.has_redirect_location:
                    url = url.join(response.headers["location"])
                    continue
                response.raise_for_status()
                mime = (media_type or response.headers.get("content-type", "")).split(";", 1)[0].strip().lower()
                extension = ".jpg" if mime == "image/jpeg" else mimetypes.guess_extension(mime) or ""
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > max_bytes:
                        raise ValueError("Media exceeds the upload limit")
                return f"whatsapp{extension}", bytes(data)
    raise ValueError("Too many Twilio media redirects")
