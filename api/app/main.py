import asyncio
import json
import logging
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from . import audit, demo, documents, extraction, record
from . import models as m
from .config import settings
from .agent import poll as twilio_poll
from .agent.channel import credentials as whatsapp_credentials
from .agent.routes import router as agent_router, twilio_webhook, webhook as webhook_router
from .db import SessionLocal, get_db, init_db
from .engine.validate import MONEY, observed_field, validate as validate_snapshot
from .fields import DOC_TYPES, FIELD_KEYS, REQUIRED_FIELDS, field_label
from .generate.pdf import TITLES, render
from .ingest import ingest
from .ingest.evidence import Evidence, page_sizes
from .ingest.normalize import normalize_field
from .llm import service as llm
from .services import fixes, generation, history, incentives, issues, priority, report, search, wrong_shipment

logging.basicConfig(level=logging.INFO)
# Authenticated Twilio URLs carry phone-number filters. Keep them out of request logs.
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(application):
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
        for sid in db.scalars(select(m.Shipment.id).where(m.Shipment.status != "closed")):
            issues.revalidate(db, sid)
        for doc in db.scalars(select(m.Document).where(m.Document.status == "extracted")):
            search.index_document(db, doc)
        db.commit()
    if application is app and settings.wa_provider == "twilio" and settings.twilio_inbound_mode == "poll" and whatsapp_credentials():
        stop = asyncio.Event()
        poller = asyncio.create_task(twilio_poll.run(stop))
        try:
            yield
        finally:
            stop.set()
            await poller
    else:
        yield


app = FastAPI(title="ExportAlpha API", version="0.1.0", lifespan=lifespan)
app.include_router(agent_router)
wa_app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
wa_app.include_router(webhook_router)
wa_app.include_router(twilio_webhook)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_methods=["*"], allow_headers=["*"])


def _ship(s: m.Shipment) -> dict:
    return {c.name: getattr(s, c.name) for c in m.Shipment.__table__.columns}


def _client_names(db) -> dict[int, str]:
    return dict(db.execute(select(m.Client.id, m.Client.name)).all())


def _doc(d: m.Document) -> dict:
    out = {c.name: getattr(d, c.name) for c in m.Document.__table__.columns
           if c.name not in ("text_content", "hold_json")}
    out["hold"] = wrong_shipment.hold_info(d)  # desk-only view: reasons and the likely match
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
    return {"usd_inr": settings.usd_inr, "usd_inr_note": settings.usd_inr_source,
            "whatsapp_mode": "live" if whatsapp_credentials() else "simulator",
            "whatsapp_provider": settings.wa_provider}


@app.get("/shipments")
def list_shipments(db: Session = Depends(get_db)):
    rows = []
    names = _client_names(db)
    for ship in db.scalars(select(m.Shipment).order_by(m.Shipment.id)):
        counts = _shipment_counts(db, ship.id)
        rows.append({**_ship(ship), "client_name": names.get(ship.client_id), "open_issues": counts["open_issues"],
                     "missing_documents": len(counts["missing_documents"])})
    return rows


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
    issues.revalidate(db, s.id)
    db.commit()
    return _ship(s)


def _get_shipment(db, sid):
    ship = db.get(m.Shipment, sid)
    if not ship:
        raise HTTPException(404, "shipment not found")
    return ship


def _shipment_counts(db, sid):
    docs = list(db.scalars(select(m.Document.status).where(m.Document.shipment_id == sid)))
    current = list(db.scalars(select(m.Issue).where(m.Issue.shipment_id == sid,
                                                    m.Issue.status != "resolved")))
    by_severity = Counter(i.severity for i in current if i.status in issues.OPEN_STATUSES)
    return {"documents": len(docs), "docs_total": len(docs), "docs_extracted": docs.count("extracted"),
            "open_issues": sum(by_severity.values()),
            "open_issues_by_severity": {k: by_severity[k] for k in ("high", "medium", "low")},
            "missing_documents": sorted(i.required_doc_type for i in current
                                        if i.kind == "missing_document" and i.required_doc_type)}


@app.get("/shipments/by-ref/{ref}")
def shipment_id_by_ref(ref: str, db: Session = Depends(get_db)):
    sid = db.scalar(select(m.Shipment.id).where(func.lower(m.Shipment.ref) == ref.strip().lower()))
    if sid is None:
        raise HTTPException(404, "shipment not found")
    return {"id": sid}


@app.get("/shipments/{sid}")
def get_shipment(sid: int, db: Session = Depends(get_db)):
    ship = _get_shipment(db, sid)
    return {**_ship(ship), "client_name": _client_names(db).get(ship.client_id), "counts": _shipment_counts(db, sid)}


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
    if dup:
        db.commit()
        return {"document": _doc(doc), "duplicate": True, "attachments": [],
                "message": f"Already uploaded as {doc.doc_type} v{doc.version}"}
    issues.revalidate(db, sid)
    if settings.auto_extract:
        extraction.queue(tasks, db, [d for d in [doc, *children] if d.status == "uploaded"])
    else:
        db.commit()
    return {"document": _doc(doc), "duplicate": False, "attachments": [_doc(c) for c in children]}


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
    doc = _get_doc(db, did)
    required = REQUIRED_FIELDS.get(doc.doc_type, ())
    return [documents.field_dict(f) for f in documents.document_fields(db, did)
            if (f.raw_value and f.raw_value.strip()) or f.field_key in required]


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
    documents.rescore(rows, evidence, {field.field_key}, number_format=evidence.numeric_hint({}))
    for f in rows:
        after = documents.field_dict(f)
        if after != before[f.id]:
            audit.log(db, "user" if f.id == fid else "system",
                      "field.confirm" if f.id == fid else "field.rescore",
                      "extracted_field", f.id, before[f.id], after)
    db.flush()
    documents.refresh_vision_evidence(db, doc.shipment_id)
    record.rebuild(db, doc.shipment_id)
    issues.revalidate(db, doc.shipment_id)
    search.index_document(db, doc)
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
        issues.revalidate(db, doc.shipment_id)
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


@app.get("/shipments/{sid}/compare")
def compare_shipment(sid: int, db: Session = Depends(get_db)):
    snapshot, by_id, fields = issues.load_snapshot(db, _get_shipment(db, sid))
    docs = snapshot.documents
    columns = [{"doc_type": d.doc_type, "document_id": d.id, "version": d.version,
                "filename": Path(by_id[d.id].file_path).name.split("_", 1)[-1]} for d in docs]
    active = {i.issue_key: i.id for i in db.scalars(select(m.Issue).where(m.Issue.shipment_id == sid,
                                                                      m.Issue.status != "resolved"))}
    by_field = {}
    for draft in validate_snapshot(snapshot):
        if draft.field_key:
            by_field.setdefault(draft.field_key, []).append(draft)
    mixed_currency = any(d.kind == "mismatch" for d in by_field.get("currency", ()))
    rows = []
    for key in FIELD_KEYS:
        required = any(key in REQUIRED_FIELDS.get(doc.doc_type, ()) for doc in docs)
        cells = {}
        for doc in docs:
            field = fields[doc.id].get(key)
            cell = None
            if observed_field(doc, key):
                field_data = documents.field_dict(field)
                cell = {k: field_data[k] for k in ("confidence", "needs_confirmation", "bbox_json",
                                                  "source_kind")}
                cell.update(value=field.normalized_value, extracted_field_id=field.id)
            cells[doc.doc_type] = cell
        populated = sum(value is not None for value in cells.values())
        if not required and not populated:
            continue
        drafts = by_field.get(key, [])
        mismatch = next((d for d in drafts if d.kind == "mismatch"), None)
        finding = mismatch or next(iter(drafts), None)
        withheld = key in MONEY and mixed_currency and populated >= 2
        status = ("mismatch" if mismatch else "missing" if finding
                  else "match" if populated >= 2 and not withheld else "single")
        label = field_label(key)
        row = {"field_key": key, "label": label, "cells": cells, "status": status}
        issue_id = active.get(finding.issue_key) if finding else None
        if issue_id is not None:
            row["issue_id"] = issue_id
        if withheld:
            row["note"] = "Money comparison skipped because currencies differ"
        rows.append(row)
    return {"columns": columns, "rows": rows}


@app.post("/shipments/{sid}/validate")
def validate_shipment(sid: int, db: Session = Depends(get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    _get_shipment(db, sid)
    rows = issues.revalidate(db, sid)
    db.commit()
    return [issues.issue_dict(row) for row in rows]


IssueStatus = Literal["open", "fix_suggested", "pending_approval", "resolved", "dismissed"]


@app.get("/shipments/{sid}/issues")
def list_issues(sid: int, status: IssueStatus | None = None, db: Session = Depends(get_db)):
    _get_shipment(db, sid)
    query = select(m.Issue).where(m.Issue.shipment_id == sid).order_by(m.Issue.id)
    if status:
        query = query.where(m.Issue.status == status)
    return [issues.issue_dict(row) for row in db.scalars(query)]


class IssueDismissal(BaseModel):
    reason: str


@app.post("/issues/{iid}/dismiss")
def dismiss_issue(iid: int, body: IssueDismissal, db: Session = Depends(get_db)):
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(422, "A dismissal reason is required")
    db.execute(text("BEGIN IMMEDIATE"))
    issue = db.get(m.Issue, iid)
    if not issue:
        raise HTTPException(404, "issue not found")
    if issue.status in ("resolved", "pending_approval"):
        raise HTTPException(409, "This issue cannot be dismissed in its current state")
    if issue.status != "dismissed":
        before = issues.issue_dict(issue)
        issue.status = "dismissed"
        audit.log(db, "user", "issue.dismiss", "issue", iid, before,
                  {**issues.issue_dict(issue), "reason": reason})
    priority.refresh_current(db, db.get(m.Shipment, issue.shipment_id))
    db.commit()
    return issues.issue_dict(issue)


def _get_issue(db, iid):
    issue = db.get(m.Issue, iid)
    if not issue:
        raise HTTPException(404, "issue not found")
    return issue


@app.post("/issues/{iid}/suggest")
async def suggest_issue(iid: int, db: Session = Depends(get_db)):
    issue = _get_issue(db, iid)
    if issue.status not in ("open", "fix_suggested"):
        raise HTTPException(409, "Issue is not open for suggestions")
    values = fixes.candidates(db, issue)
    args = (issue.kind, issue.issue_key, issue.field_key, issue.required_doc_type, values)
    db.rollback()
    async with extraction.lock:
        suggestion = await run_in_threadpool(fixes.propose, *args)
    db.execute(text("BEGIN IMMEDIATE"))
    issue = _get_issue(db, iid)
    if issue.status not in ("open", "fix_suggested") or fixes.candidates(db, issue) != values:
        raise HTTPException(409, "Issue changed while requesting a suggestion")
    before = issues.issue_dict(issue)
    issue.suggested_value, issue.suggestion_document_id, issue.suggestion_reason, issue.suggestion_method = suggestion
    issue.status = "fix_suggested"
    if before != issues.issue_dict(issue):
        audit.log(db, "system:suggest", "issue.suggest", "issue", iid, before, issues.issue_dict(issue))
    db.commit()
    return issues.issue_dict(issue)


class HoldDecision(BaseModel):
    actor: str


def _held_doc(db, did):
    doc = _get_doc(db, did)
    if not doc.held:
        raise HTTPException(409, "Document is not held")
    return doc


@app.post("/documents/{did}/use-anyway")
def use_anyway(did: int, body: HoldDecision, db: Session = Depends(get_db)):
    doc = _held_doc(db, did)
    wrong_shipment.clear_hold(db, doc, _actor(body.actor))
    db.commit()
    return _doc(doc)


@app.post("/documents/{did}/move-to-match")
def move_to_match(did: int, body: HoldDecision, db: Session = Depends(get_db)):
    doc = _held_doc(db, did)
    try:
        wrong_shipment.move(db, doc, _actor(body.actor))
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    return _doc(doc)


class IssueAcceptance(BaseModel):
    value: str | int | float | None = None
    actor: str


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = ""
    actor: str


def _actor(value):
    if not value.strip():
        raise HTTPException(422, "An actor is required")
    return value.strip()


@app.post("/issues/{iid}/accept")
def accept_issue(iid: int, body: IssueAcceptance, db: Session = Depends(get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    result = fixes.accept(db, _get_issue(db, iid), body.value, _actor(body.actor))
    db.commit()
    return result


@app.get("/approvals")
def list_approvals(status: Literal["pending", "approved", "rejected"] | None = None,
                   db: Session = Depends(get_db)):
    rows = select(m.Approval).order_by(m.Approval.id.desc())
    if status:
        rows = rows.where(m.Approval.status == status)
    return [fixes.approval_dict(row) for row in db.scalars(rows)]


@app.post("/approvals/{aid}/decide")
def decide_approval(aid: int, body: ApprovalDecision, db: Session = Depends(get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    approval = db.get(m.Approval, aid)
    if not approval:
        raise HTTPException(404, "approval not found")
    result = fixes.decide(db, approval, body.decision, _actor(body.actor), body.note.strip())
    db.commit()
    return result


@app.get("/shipments/{sid}/report.txt")
def shipment_report(sid: int, db: Session = Depends(get_db)):
    # Desk-side endpoint: like every /shipments route it has no client auth. Clients only get the link via the bot.
    ship = _get_shipment(db, sid)
    stamp = (datetime.utcnow() + timedelta(hours=5, minutes=30)).strftime("%Y%m%d-%H%M")
    return Response(report.build_report_text(db, ship), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{ship.ref}-report-{stamp}.txt"'})


@app.get("/shipments/{sid}/incentives")
def shipment_incentives(sid: int, db: Session = Depends(get_db)):
    return incentives.shipment_incentives(db, _get_shipment(db, sid), issues.OPEN_STATUSES)


class IncentiveSimulation(BaseModel):
    shipment_id: int
    fob_value: Decimal


@app.post("/incentives/simulate")
def simulate_incentive(body: IncentiveSimulation, db: Session = Depends(get_db)):
    return incentives.simulate(db, _get_shipment(db, body.shipment_id), body.fob_value, issues.OPEN_STATUSES)

@app.get("/queue")
def queue_shipments(db: Session = Depends(get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    now = datetime.utcnow()
    rows = []
    names = _client_names(db)
    for shipment in db.scalars(select(m.Shipment).where(m.Shipment.status != "closed")):
        priority_result = priority.refresh_current(db, shipment, now)
        rows.append({**_ship(shipment), "client_name": names.get(shipment.client_id), **priority_result,
                     "documents_checked": priority.checked_documents(db, shipment.id)})
    db.commit()
    return sorted(rows, key=lambda row: (-row["score"], row["id"]))


@app.get("/shipments/{sid}/priority-history")
def priority_history(sid: int, db: Session = Depends(get_db)):
    _get_shipment(db, sid)
    events = db.scalars(select(m.AuditEvent).where(m.AuditEvent.entity == "shipment",
                        m.AuditEvent.entity_id == sid, m.AuditEvent.action == "priority_changed")
                        .order_by(m.AuditEvent.id.desc()))
    return [{"id": e.id, "ts": e.ts, "actor": e.actor, "before": json.loads(e.before_json),
             "after": json.loads(e.after_json)} for e in events]

@app.get("/shipments/{sid}/generate/readiness")
def generation_readiness(sid: int, db: Session = Depends(get_db)):
    _get_shipment(db, sid)
    return generation.readiness(db, sid)


@app.post("/shipments/{sid}/generate/{doc_type}", status_code=201)
def generate_document(sid: int, doc_type: str, force: bool = False, db: Session = Depends(get_db)):
    if doc_type not in TITLES:
        raise HTTPException(422, "Supported generation types are CI, PL and SB")
    db.execute(text("BEGIN IMMEDIATE"))
    ship = _get_shipment(db, sid)
    checks = generation.readiness(db, sid)[doc_type]
    if not checks["ready"] and not force:
        raise HTTPException(409, {"missing": checks["missing"], "blocked": checks["blocked"]})
    timestamp = datetime.utcnow()
    data = render(doc_type, ship.ref, checks["fields"], timestamp, force)
    filename = f"{ship.ref}-{doc_type}-{timestamp:%Y%m%dT%H%M%S%f}.pdf"
    doc, _, _ = documents.create_document(db, ship, filename, data, doc_type, "generated")
    doc.status, doc.progress = "extracted", "Generated from shipment record"
    doc.text_content = "\n".join(f"{f['field_key']} {f['value']}" for f in checks["fields"] if f["value"])
    audit.log(db, "user", "document.generate", "document", doc.id, None,
              {"shipment_id": sid, "doc_type": doc_type, "force": force, "version": doc.version,
               "fields": checks["fields"]})
    search.index_document(db, doc)
    db.commit()
    return _doc(doc)

@app.get("/search")
def search_exportalpha(q: str = Query("", max_length=300), buyer: str = Query("", max_length=200),
                       hs: str = Query("", pattern=r"^\d{0,8}$"), doc_type: str | None = None,
                       limit: int = Query(25, ge=1, le=100), db: Session = Depends(get_db)):
    if doc_type and doc_type not in DOC_TYPES:
        raise HTTPException(422, "unknown doc_type")
    return search.search(db, q, buyer.strip(), hs, doc_type, limit)


@app.get("/shipments/{sid}/reference")
def shipment_reference(sid: int, db: Session = Depends(get_db)):
    return history.reference(db, _get_shipment(db, sid))


@app.get("/documents/{did}/versions")
def document_versions(did: int, db: Session = Depends(get_db)):
    return history.versions(db, _get_doc(db, did))


@app.get("/shipments/{sid}/timeline")
def shipment_timeline(sid: int, db: Session = Depends(get_db)):
    _get_shipment(db, sid)
    return history.timeline(db, sid)


RULE_COLUMNS = ("id", "scheme", "hs_prefix", "rate_pct", "cap_per_unit", "effective_from", "effective_to",
                "source_ref", "note")


@app.get("/rules")
def rules(db: Session = Depends(get_db)):
    """Read-only reference data: incentive rule versions and required documents by cargo type."""
    versions = [{c: getattr(r, c) for c in RULE_COLUMNS}
                for r in db.scalars(select(m.RuleVersion).order_by(m.RuleVersion.scheme, m.RuleVersion.hs_prefix,
                                                                   m.RuleVersion.effective_from.desc()))]
    requirements = [{"cargo_type": c.cargo_type, "required_doc_type": c.required_doc_type,
                     "regulatory": c.regulatory}
                    for c in db.scalars(select(m.CargoRequirement).order_by(m.CargoRequirement.cargo_type,
                                                                            m.CargoRequirement.required_doc_type))]
    # "rules" is the same list under the key the web client already reads.
    return {"rodtep": versions, "rules": versions, "cargo_requirements": requirements}


@app.post("/admin/reset-demo")
def reset_demo(request: Request):
    """Restore the seeded starting state inside this process (safe while the server runs)."""
    if not settings.demo_mode:
        raise HTTPException(404, "Not found")
    if request.client is None or request.client.host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(403, "Demo reset is only available from the local machine")
    try:
        return demo.reset()
    except demo.ResetBlocked as e:
        raise HTTPException(409, str(e))
