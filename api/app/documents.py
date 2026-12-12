"""Document creation (sha256 dedupe, versioning, email attachments) and extraction."""
import hashlib
import json
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import audit
from . import models as m
from .config import settings
from .fields import DOC_TYPES
from .ingest import detect_format, ingest
from .ingest.normalize import normalize_field
from .llm import service as llm

CONFIDENCE_THRESHOLD = 0.75  # below => "needs confirmation" (docs/02)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_document(db: Session, shipment: m.Shipment, filename: str, data: bytes,
                    doc_type: str | None = None, channel: str = "web", actor: str = "user",
                    provider=None) -> tuple[m.Document, bool, list[m.Document]]:
    """Returns (document, duplicate, attachment_documents).
    Same sha256 on the same shipment returns the existing document. Otherwise a document of the
    same doc_type already on the shipment is superseded (version + 1)."""
    fmt = detect_format(filename)
    if fmt is None:
        raise ValueError(f"unsupported file type: {filename}")
    if doc_type is not None and doc_type not in DOC_TYPES:
        raise ValueError(f"unknown doc_type: {doc_type}")
    sha = sha256_hex(data)
    if dup := db.scalar(select(m.Document).where(m.Document.shipment_id == shipment.id,
                                                 m.Document.sha256 == sha)):
        return dup, True, []

    doc_input, attachments = ingest(data, fmt)
    if doc_type is None:
        try:  # classification needs the LLM (or its cache); upload must still work without it
            doc_type = llm.classify(doc_input, sha, provider)[0].doc_type
        except Exception:  # noqa: BLE001
            doc_type = "OTHER"

    prev = None
    if doc_type != "OTHER":
        prev = db.scalar(select(m.Document).where(
            m.Document.shipment_id == shipment.id, m.Document.doc_type == doc_type
        ).order_by(m.Document.version.desc()))
    path = settings.upload_dir / str(shipment.id) / f"{sha[:12]}_{Path(filename).name}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    doc = m.Document(shipment_id=shipment.id, doc_type=doc_type, source_format=fmt, channel=channel,
                     file_path=str(path), sha256=sha, version=(prev.version + 1) if prev else 1,
                     supersedes_id=prev.id if prev else None, status="uploaded")
    db.add(doc)
    db.flush()
    audit.log(db, actor, "document.upload", "document", doc.id, None,
              {"filename": filename, "doc_type": doc_type, "version": doc.version, "sha256": sha})
    children = []
    for name, payload in attachments:
        if detect_format(name) is None:
            continue
        child, _, _ = create_document(db, shipment, name, payload, None, "email", actor, provider)
        children.append(child)
    return doc, False, children


def extract_document(db: Session, doc: m.Document, provider=None, actor: str = "system"):
    """Ingest -> LLM (or cache) -> normalize -> extracted_field rows. Returns (fields, cache_hit)."""
    data = Path(doc.file_path).read_bytes()
    doc_input, _ = ingest(data, doc.source_format)
    doc.status = "extracting"
    db.commit()
    try:
        fields, hit = llm.extract_fields(doc_input, doc.sha256, provider)
    except Exception:
        doc.status = "failed"
        db.commit()
        raise
    db.query(m.ExtractedField).filter(m.ExtractedField.document_id == doc.id).delete()
    for key, fv in fields.items():
        raw = fv["value"]
        db.add(m.ExtractedField(
            document_id=doc.id, field_key=key, raw_value=None if raw is None else str(raw),
            normalized_value=normalize_field(key, raw), confidence=fv["confidence"],
            page=fv["page"], source_snippet=fv["source_snippet"]))
    doc.text_content = doc_input.text
    doc.status = "extracted"
    audit.log(db, actor, "document.extract", "document", doc.id, None,
              {"cache_hit": hit, "model": (provider or llm.get_provider()).model})
    _index(db, doc, fields)
    db.commit()
    return fields, hit


def _index(db: Session, doc: m.Document, fields: dict) -> None:
    ship = db.get(m.Shipment, doc.shipment_id)
    buyer = (fields.get("buyer_name") or {}).get("value") or ""
    db.execute(text("DELETE FROM doc_fts WHERE document_id = :d"), {"d": doc.id})
    db.execute(text("INSERT INTO doc_fts(document_id, shipment_ref, buyer, doc_type, text) "
                    "VALUES (:d,:r,:b,:t,:x)"),
               {"d": doc.id, "r": ship.ref, "b": str(buyer), "t": doc.doc_type,
                "x": doc.text_content or ""})


def field_dict(f: m.ExtractedField) -> dict:
    return {"id": f.id, "document_id": f.document_id, "field_key": f.field_key,
            "raw_value": f.raw_value, "normalized_value": f.normalized_value,
            "confidence": f.confidence, "page": f.page, "source_snippet": f.source_snippet,
            "bbox": json.loads(f.bbox_json) if f.bbox_json else None,
            "needs_confirmation": f.confidence < CONFIDENCE_THRESHOLD,
            "verified_by": f.verified_by}
