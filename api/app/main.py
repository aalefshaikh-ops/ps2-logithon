import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import audit, documents
from . import models as m
from .config import settings
from .db import get_db, init_db
from .llm import service as llm
from .llm.ollama import OllamaError

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_):
    init_db()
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
async def upload_document(sid: int, file: UploadFile = File(...), doc_type: str | None = Form(None),
                          channel: str = Form("web"), db: Session = Depends(get_db)):
    s = db.get(m.Shipment, sid)
    if not s:
        raise HTTPException(404, "shipment not found")
    if channel not in ("web", "whatsapp", "email", "generated"):
        raise HTTPException(422, "invalid channel")
    data = await file.read()
    if not data:
        raise HTTPException(422, "empty file")
    try:
        doc, dup, children = documents.create_document(db, s, file.filename or "upload", data,
                                                       doc_type or None, channel)
    except ValueError as e:
        raise HTTPException(422, str(e))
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


@app.post("/documents/{did}/extract")
def extract(did: int, db: Session = Depends(get_db)):
    d = _get_doc(db, did)
    try:
        _, hit = documents.extract_document(db, d)
    except OllamaError as e:
        raise HTTPException(503, f"LLM unavailable and no cached result for this document: {e}")
    rows = db.scalars(select(m.ExtractedField).where(m.ExtractedField.document_id == did)
                      .order_by(m.ExtractedField.id))
    return {"document": _doc(d), "cache_hit": hit, "fields": [documents.field_dict(f) for f in rows]}


@app.get("/documents/{did}/fields")
def fields(did: int, db: Session = Depends(get_db)):
    _get_doc(db, did)
    rows = db.scalars(select(m.ExtractedField).where(m.ExtractedField.document_id == did)
                      .order_by(m.ExtractedField.id))
    return [documents.field_dict(f) for f in rows]
