import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Literal
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import audit, documents, extraction, record
from . import models as m
from .config import settings
from .db import SessionLocal, get_db, init_db
from .fields import DOC_TYPES
from .ingest import ingest
from .ingest.evidence import Evidence, page_sizes
from .ingest.normalize import normalize_field
from .llm import service as llm

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_):
    init_db()
    extraction.lock = asyncio.Lock()
    with SessionLocal() as db:
        for doc in db.scalars(select(m.Document).where(m.Document.status == "extracting")):
            extraction.fail(db, doc, "Server restarted before extraction completed")
        has_documents = select(m.Document.id).where(m.Document.shipment_id == m.Shipment.id).exists()
        for ship in db.scalars(select(m.Shipment).where(m.Shipment.status == "open", ~has_documents)):
            ship.status = "awaiting_documents"
            audit.log(db, "system", "shipment.status", "shipment", ship.id,
                      {"status": "open"}, {"status": ship.status})
        db.commit()
    yield


app = FastAPI(title="ExportAlpha API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_methods=["*"], allow_headers=["*"])


def _ship(s: m.Shipment) -> dict:
    return {c.name: getattr(s, c.name) for c in m.Shipment.__table__.columns}


def _doc(d: m.Document) -> dict:
    out = {c.name: getattr(d, c.name) for c in m.Document.__table__.columns if c.name != "text_content"}
    return out


class ShipmentIn(BaseModel):
    ref: str
    client_id: int
    cargo_type: str = "general"
    product: str | None = None
    origin_port: str | None = None
    dest_port: str | None = None
    dest_country: str | None = None
    incoterm: str | None = None
    currency: str | None = None


@app.get("/health")
def health():
    p = llm.get_provider()
    return {"status": "ok", "provider": p.name, "ollama": p.health()}


@app.get("/config")
def config():
    return {"usd_inr": settings.usd_inr, "usd_inr_note": "illustrative rate, not a market quote"}


@app.get("/shipments")
def list_shipments(db: Session = Depends(get_db)):
    return [_ship(s) for s in db.scalars(select(m.Shipment).order_by(m.Shipment.id))]


@app.post("/shipments", status_code=201)
def create_shipment(body: ShipmentIn, db: Session = Depends(get_db)):
    if not db.get(m.Client, body.client_id):
        raise HTTPException(422, "unknown client_id")
    s = m.Shipment(**body.model_dump())
    db.add(s)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"shipment ref {body.ref} already exists")
    audit.log(db, "user", "shipment.create", "shipment", s.id, None, body.model_dump())
    db.commit()
    return _ship(s)


@app.get("/shipments/{sid}")
def get_shipment(sid: int, db: Session = Depends(get_db)):
    s = db.get(m.Shipment, sid)
    if not s:
        raise HTTPException(404, "shipment not found")
    n_docs = db.scalar(select(func.count()).select_from(m.Document).where(m.Document.shipment_id == sid))
    n_open = db.scalar(select(func.count()).select_from(m.Issue).where(
        m.Issue.shipment_id == sid, m.Issue.status.in_(["open", "fix_suggested", "pending_approval"])))
    return {**_ship(s), "counts": {"documents": n_docs, "open_issues": n_open}}


@app.get("/shipments/{sid}/documents")
def list_documents(sid: int, db: Session = Depends(get_db)):
    if not db.get(m.Shipment, sid):
        raise HTTPException(404, "shipment not found")
    return [_doc(d) for d in db.scalars(select(m.Document).where(m.Document.shipment_id == sid)
                                        .order_by(m.Document.id))]


@app.post("/shipments/{sid}/documents")
async def upload_document(sid: int, tasks: BackgroundTasks, file: UploadFile = File(...), doc_type: str | None = Form(None),
                          channel: str = Form("web"), db: Session = Depends(get_db)):
    if channel not in ("web", "whatsapp", "email", "generated"):
        raise HTTPException(422, "invalid channel")
    data = await file.read()
    if not data:
        raise HTTPException(422, "empty file")
    db.execute(text("BEGIN IMMEDIATE"))
    s = db.get(m.Shipment, sid)
    if not s:
        raise HTTPException(404, "shipment not found")
    try:
        doc, dup, children = documents.create_document(db, s, file.filename or "upload", data,
                                                       doc_type or None, channel,
                                                       defer_classification=True)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if settings.auto_extract:
        extraction.queue(tasks, db, [d for d in [doc, *children] if d.status == "uploaded"])
    else:
        db.commit()
    return {"document": _doc(doc), "duplicate": dup, "attachments": [_doc(c) for c in children]}


def _get_doc(db, did) -> m.Document:
    d = db.get(m.Document, did)
    if not d:
        raise HTTPException(404, "document not found")
    return d


@app.get("/documents/{did}/file")
def document_file(did: int, db: Session = Depends(get_db)):
    d = _get_doc(db, did)
    return FileResponse(d.file_path, filename=d.file_path.rsplit("/", 1)[-1].split("_", 1)[-1])


@app.get("/documents/{did}")
def document_status(did: int, db: Session = Depends(get_db)):
    return _doc(_get_doc(db, did))


@app.get("/documents/{did}/pages")
def document_pages(did: int, db: Session = Depends(get_db)):
    doc = _get_doc(db, did)
    return page_sizes(doc.file_path, doc.source_format)


@app.post("/documents/{did}/extract", status_code=202)
async def extract(did: int, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    doc = _get_doc(db, did)
    queued = extraction.queue(tasks, db, [doc])
    return {"document": _doc(doc), "queued": bool(queued)}


@app.post("/shipments/{sid}/extract-all", status_code=202)
async def extract_all(sid: int, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    if not db.get(m.Shipment, sid):
        raise HTTPException(404, "shipment not found")
    docs = db.scalars(select(m.Document).where(
        m.Document.shipment_id == sid, m.Document.status == "uploaded").order_by(m.Document.id))
    return {"queued_document_ids": extraction.queue(tasks, db, list(docs))}


@app.get("/documents/{did}/fields")
def fields(did: int, db: Session = Depends(get_db)):
    _get_doc(db, did)
    return [documents.field_dict(f) for f in documents.document_fields(db, did)]


class FieldConfirmation(BaseModel):
    value: str | int | float | None = None
    confirm: Literal[True]


@app.patch("/extracted-fields/{fid}")
def confirm_field(fid: int, body: FieldConfirmation, db: Session = Depends(get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    field = db.get(m.ExtractedField, fid)
    if not field:
        raise HTTPException(404, "field not found")
    doc = _get_doc(db, field.document_id)
    if doc.status == "extracting":
        raise HTTPException(409, "document extraction is in progress")
    rows = documents.document_fields(db, doc.id)
    before = {f.id: documents.field_dict(f) for f in rows}
    if "value" in body.model_fields_set:
        field.raw_value = None if body.value is None else str(body.value)
        field.normalized_value = normalize_field(field.field_key, body.value)
    if field.normalized_value is None:
        raise HTTPException(422, "confirmation requires a value")
    field.verified_by, field.verified_at = "user", datetime.utcnow()
    data = Path(doc.file_path).read_bytes()
    source_text = doc.text_content
    if source_text is None and doc.source_format in {"email", "csv"}:
        source_text = ingest(data, doc.source_format)[0].text
    evidence = Evidence(data, doc.source_format, source_text)
    documents.rescore(rows, evidence, {field.field_key})
    for f in rows:
        after = documents.field_dict(f)
        if after != before[f.id]:
            audit.log(db, "user" if f.id == fid else "system",
                      "field.confirm" if f.id == fid else "field.rescore",
                      "extracted_field", f.id, before[f.id], after)
    record.rebuild(db, doc.shipment_id)
    db.commit()
    return documents.field_dict(field)


class DocumentTypeOverride(BaseModel):
    doc_type: str


@app.patch("/documents/{did}")
async def override_type(did: int, body: DocumentTypeOverride, tasks: BackgroundTasks,
                        db: Session = Depends(get_db)):
    if body.doc_type not in DOC_TYPES:
        raise HTTPException(422, "unknown doc_type")
    db.execute(text("BEGIN IMMEDIATE"))
    doc = _get_doc(db, did)
    if doc.status == "extracting":
        raise HTTPException(409, "document extraction is in progress")
    before = _doc(doc)
    changed = doc.doc_type != body.doc_type
    doc.classification_pending = False
    if changed:
        doc.doc_type = body.doc_type
        doc.type_override = True
        for field in documents.document_fields(db, did):
            audit.log(db, "system", "field.remove", "extracted_field", field.id,
                      documents.field_dict(field))
            db.delete(field)
        record.rebuild(db, doc.shipment_id)
    if before != _doc(doc):
        audit.log(db, "user", "document.override_type", "document", did, before, _doc(doc))
    if changed:
        extraction.queue(tasks, db, [doc])
    else:
        db.commit()
    return _doc(doc)


@app.get("/shipments/{sid}/record")
def shipment_record(sid: int, db: Session = Depends(get_db)):
    if not db.get(m.Shipment, sid):
        raise HTTPException(404, "shipment not found")
    rows = db.scalars(select(m.ShipmentField).where(m.ShipmentField.shipment_id == sid)
                      .order_by(m.ShipmentField.field_key))
    return [record.record_dict(row) for row in rows]
