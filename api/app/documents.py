"""Document creation (sha256 dedupe, versioning, email attachments) and extraction."""
import hashlib
import json
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import audit, record
from . import models as m
from .config import settings
from .fields import DOC_TYPES, NUMERIC_FIELDS
from .ingest import detect_format, ingest
from .engine.confidence import THRESHOLD, score_field
from .ingest.evidence import Evidence, match
from .ingest.normalize import normalize_field
from .llm import service as llm
from .services import issues, search, wrong_shipment

def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_document(db: Session, shipment: m.Shipment, filename: str, data: bytes,
                    doc_type: str | None = None, channel: str = "web", actor: str = "user",
                    provider=None, *, defer_classification=False) -> tuple[m.Document, bool, list[m.Document]]:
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
    pending = doc_type is None and defer_classification
    if doc_type is None and not pending:
        try:  # classification needs the LLM (or its cache); upload must still work without it
            doc_type = llm.classify(doc_input, sha, provider)[0].doc_type
        except Exception:  # noqa: BLE001
            doc_type = "OTHER"

    path = settings.upload_dir / str(shipment.id) / f"{sha[:12]}_{Path(filename).name}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    doc = m.Document(shipment_id=shipment.id, doc_type=doc_type or "OTHER", source_format=fmt, channel=channel,
                     file_path=str(path), sha256=sha, classification_pending=pending, status="uploaded",
                     progress="Uploaded")
    set_type(db, doc, doc.doc_type)
    db.add(doc)
    db.flush()
    audit.log(db, actor, "document.upload", "document", doc.id, None,
              {"filename": filename, "doc_type": doc_type, "version": doc.version, "sha256": sha})
    if shipment.status == "awaiting_documents":
        shipment.status = "open"
        audit.log(db, actor, "shipment.status", "shipment", shipment.id,
                  {"status": "awaiting_documents"}, {"status": "open"})
    children = []
    for name, payload in attachments:
        if detect_format(name) is None:
            continue
        child, _, _ = create_document(db, shipment, name, payload, None, "email", actor, provider,
                                      defer_classification=defer_classification)
        children.append(child)
    return doc, False, children


def set_type(db: Session, doc: m.Document, doc_type: str) -> None:
    prev = None
    if doc_type != "OTHER":
        prev = db.scalar(select(m.Document).where(
            m.Document.shipment_id == doc.shipment_id, m.Document.doc_type == doc_type,
            m.Document.id != doc.id if doc.id else True,
        ).order_by(m.Document.version.desc(), m.Document.id.desc()))
    doc.doc_type = doc_type
    doc.version = prev.version + 1 if prev else 1
    doc.supersedes_id = prev.id if prev else None


def document_fields(db, document_id):
    return list(db.scalars(select(m.ExtractedField).where(
        m.ExtractedField.document_id == document_id).order_by(m.ExtractedField.id)))


TEXT_SOURCES = ("pdf_text", "cell", "email_text")


def _vision_evidence(key, value, snippet, peers, number_format=None):
    """Evidence for model-read (photo/scan) fields, which have no text layer to check against."""
    if not value:
        return 0.0, "unverified"
    if value in (peers or {}).get(key, ()):
        return 0.9, "corroborated"
    if match(key, value, snippet or "", hint=number_format)[0] > 0:
        return 0.6, "snippet"
    return 0.2, "unverified"


def peer_values(db, doc):
    """field_key -> normalized values read from a text source on the shipment's other current documents."""
    latest = {}
    for d in db.scalars(select(m.Document).where(m.Document.shipment_id == doc.shipment_id,
                                                 m.Document.id != doc.id, m.Document.doc_type != "OTHER",
                                                 m.Document.doc_type != doc.doc_type)):  # not its own earlier versions
        if not d.held and (d.doc_type not in latest or (d.version, d.id) > (latest[d.doc_type].version, latest[d.doc_type].id)):
            latest[d.doc_type] = d
    peers = {}
    for d in latest.values():
        for f in document_fields(db, d.id):
            if f.source_kind in TEXT_SOURCES and f.normalized_value:
                peers.setdefault(f.field_key, set()).add(f.normalized_value)
    return peers


def rescore(rows, evidence, changed_keys=None, number_format=None, peers=None):
    values = {f.field_key: f.normalized_value for f in rows}
    for f in rows:
        detail = json.loads(f.confidence_detail) if f.confidence_detail else {}
        basis = detail.get("evidence_basis")
        if changed_keys is None or f.field_key in changed_keys or not detail:
            measured, f.source_kind, f.page, bbox, f.source_snippet = evidence.locate(
                f.field_key, f.normalized_value, f.page, f.source_snippet, number_format)
            f.bbox_json = json.dumps(bbox) if bbox else None
            basis = None
            if f.source_kind == "vision":
                measured, basis = _vision_evidence(f.field_key, f.normalized_value, f.source_snippet, peers, number_format)
        else:
            measured = detail["evidence"]
        f.confidence, detail = score_field(f.field_key, values, measured,
                                           detail.get("model", f.confidence), bool(f.verified_by),
                                           numeric_parse_failed=f.field_key in NUMERIC_FIELDS
                                           and bool(f.raw_value and f.raw_value.strip()) and f.normalized_value is None,
                                           evidence_basis=basis)
        if basis:
            detail["evidence_basis"] = basis
        f.confidence_detail = json.dumps(detail)


def refresh_vision_evidence(db, shipment_id, skip_id=None):
    """Re-derive photo/scan evidence for a shipment's current documents.
    Peer evidence is only known once the other documents exist, so call this whenever the peer set changes:
    a document finished extracting, a document moved shipments, or a hold was cleared.
    Shortcut: snippet matching here has no number-format hint (not stored); upgrade if a locale-specific scan misses."""
    for d in db.scalars(select(m.Document).where(m.Document.shipment_id == shipment_id, m.Document.held.is_(False),
                                                 m.Document.status == "extracted", m.Document.doc_type != "OTHER")):
        rows = document_fields(db, d.id)
        vision = [f for f in rows if f.source_kind == "vision" and not f.verified_by and f.confidence_detail]
        if not vision or d.id == skip_id:
            continue
        peers, values = peer_values(db, d), {f.field_key: f.normalized_value for f in rows}
        for f in vision:
            detail = json.loads(f.confidence_detail)
            measured, basis = _vision_evidence(f.field_key, f.normalized_value, f.source_snippet, peers)
            f.confidence, detail = score_field(f.field_key, values, measured, detail.get("model", f.confidence), False,
                                               numeric_parse_failed=f.field_key in NUMERIC_FIELDS
                                               and bool(f.raw_value and f.raw_value.strip()) and f.normalized_value is None,
                                               evidence_basis=basis)
            detail["evidence_basis"] = basis
            f.confidence_detail = json.dumps(detail)


def extract_document(db: Session, doc: m.Document, provider=None, actor: str = "system"):
    """Extract and materialize fields, source evidence and record in one transaction."""
    data = Path(doc.file_path).read_bytes()
    doc_input, _ = ingest(data, doc.source_format)
    classification = None
    if doc.classification_pending:
        classification = llm.classify(doc_input, doc.sha256, provider)[0]
    fields, hit = llm.extract_fields(doc_input, doc.sha256, provider,
                                     doc_type=doc.doc_type if doc.type_override else None, strict=True)
    evidence = Evidence(data, doc.source_format, doc_input.text)
    number_format = evidence.numeric_hint(fields)
    # Acquire the SQLite write lock before reading the fields used to rebuild the record.
    db.execute(text("BEGIN IMMEDIATE"))
    if classification is not None:
        before = doc.doc_type
        set_type(db, doc, classification.doc_type)
        doc.classification_pending = False
        audit.log(db, actor, "document.classify", "document", doc.id, {"doc_type": before},
                  classification.model_dump())
    existing = {f.field_key: f for f in document_fields(db, doc.id)}
    before = [field_dict(f) for f in existing.values()]
    rows = []
    for key, fv in fields.items():
        f = existing.get(key)
        if not f:
            f = m.ExtractedField(document_id=doc.id, field_key=key)
            db.add(f)
        if not f.verified_by:
            raw = fv["value"]
            f.raw_value = None if raw is None else str(raw)
            f.normalized_value = normalize_field(key, raw, number_format)
            f.confidence = fv["confidence"]
            f.confidence_detail = None
            f.page = fv["page"]
            f.source_snippet = fv["source_snippet"]
        rows.append(f)
    rescore(rows, evidence, number_format=number_format, peers=peer_values(db, doc))
    doc.text_content = doc_input.text
    doc.status = "extracted"
    doc.progress = ("Not recognised as an export document; not used in checks"
                    if doc.doc_type == "OTHER" else "Extraction complete")
    doc.error = None
    db.flush()
    if hold := wrong_shipment.assess(db, doc):
        wrong_shipment.apply_hold(db, doc, hold)
    refresh_vision_evidence(db, doc.shipment_id, skip_id=doc.id)  # earlier photos may now have a second source
    audit.log(db, actor, "document.extract", "document", doc.id,
              {"status": "extracting", "fields": before},
              {"status": doc.status, "cache_hit": hit, "model": (provider or llm.get_provider()).model,
               "fields": [field_dict(f) for f in rows]})
    search.index_document(db, doc)
    record.rebuild(db, doc.shipment_id)
    issues.revalidate(db, doc.shipment_id)
    db.commit()
    return fields, hit


def field_dict(f: m.ExtractedField) -> dict:
    bbox = json.loads(f.bbox_json) if f.bbox_json else None
    return {"id": f.id, "document_id": f.document_id, "field_key": f.field_key,
            "raw": f.raw_value, "normalized": f.normalized_value,
            "raw_value": f.raw_value, "normalized_value": f.normalized_value,
            "confidence": f.confidence, "page": f.page, "source_snippet": f.source_snippet,
            "bbox": bbox, "bbox_json": bbox, "source_kind": f.source_kind,
            "confidence_detail": json.loads(f.confidence_detail) if f.confidence_detail else None,
            "needs_confirmation": bool(f.raw_value and f.raw_value.strip()) and not f.verified_by
            and (not f.confidence_detail or f.confidence < THRESHOLD),
            "verified_by": f.verified_by, "verified_at": f.verified_at}
