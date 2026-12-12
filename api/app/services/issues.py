"""Persist deterministic validation results inside the calling shipment transaction."""
import hashlib
import json
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from .. import audit, record
from .. import models as m
from ..fields import NUMERIC_FIELDS
from ..engine.validate import (DocumentSnapshot, FieldSnapshot, ShipmentSnapshot,
                               latest_documents, validate)

from . import incentives, priority, wrong_shipment

OPEN_STATUSES = ("open", "fix_suggested", "pending_approval")
ACTOR = "system:revalidate"


def issue_dict(issue: m.Issue) -> dict:
    out = {c.name: getattr(issue, c.name) for c in m.Issue.__table__.columns}
    for key in ("values_json", "document_ids_json"):
        out[key] = json.loads(out[key]) if out[key] else []
    out["resolution_json"] = json.loads(issue.resolution_json) if issue.resolution_json else None
    return out


def values_hash(values):
    basis = sorted((v["doc_type"], v["value"]) for v in values)
    return hashlib.sha256(json.dumps(basis).encode()).hexdigest()


def _decision_value(field_key, value):
    if value is None or field_key not in NUMERIC_FIELDS:
        return value
    try:
        number = Decimal(value)
    except InvalidOperation:
        return value
    return number if number.is_finite() else value


def _decision_unchanged(issue, before, values):
    if issue.status != "resolved" or not issue.decision_hash or not before["resolution_json"]:
        return False
    field = issue.field_key
    previous = {v["doc_type"]: _decision_value(field, v["value"]) for v in before["values_json"]}
    approved = _decision_value(field, before["resolution_json"]["value"])
    return all(_decision_value(field, v["value"]) == previous.get(v["doc_type"], approved)
               for v in values)


def _cancel_approvals(db, issue):
    for pending in db.scalars(select(m.Approval).where(m.Approval.issue_id == issue.id,
                                                       m.Approval.status == "pending")):
        pending.status, pending.decided_at, pending.decided_by = "rejected", datetime.utcnow(), ACTOR
        pending.note = "The underlying issue changed"
        audit.log(db, ACTOR, "approval.invalidate", "approval", pending.id,
                  {"status": "pending"}, {"status": pending.status, "note": pending.note})


def load_snapshot(db, shipment: m.Shipment):
    docs = db.scalars(select(m.Document).where(m.Document.shipment_id == shipment.id))
    by_id = {d.id: d for d in docs}
    latest = latest_documents([DocumentSnapshot(d.id, d.doc_type, d.version, {}) for d in by_id.values()
                               if not d.classification_pending and d.channel != "generated" and not d.held])
    fields = {doc.id: {} for doc in latest}
    if fields:
        for f in db.scalars(select(m.ExtractedField).where(m.ExtractedField.document_id.in_(fields))
                            .order_by(m.ExtractedField.id)):
            fields[f.document_id][f.field_key] = f
    docs = [DocumentSnapshot(d.id, d.doc_type, d.version, {
        key: FieldSnapshot(f.normalized_value, f.source_snippet, bool(f.verified_by)) for key, f in fields[d.id].items()
    }, ready=bool(fields[d.id]) or by_id[d.id].status == "extracted") for d in latest]
    requirements = db.scalars(select(m.CargoRequirement).where(
        m.CargoRequirement.cargo_type == shipment.cargo_type))
    snapshot = ShipmentSnapshot(docs, shipment.cargo_type, {
        shipment.cargo_type: {r.required_doc_type: r.regulatory for r in requirements}})
    return snapshot, by_id, fields


def _sync_wrong_documents(db, shipment_id, existing, documents):
    """One high-severity issue per held document; resolved once the hold is cleared or the file moves."""
    by_key = {i.issue_key: i for i in existing}
    live = set()
    for doc in documents.values():
        if not doc.held:
            continue
        key = hashlib.sha1(f"wrong_document|{doc.id}".encode()).hexdigest()
        live.add(key)
        issue = by_key.get(key)
        before = issue_dict(issue) if issue else None
        if issue is None:
            issue = m.Issue(shipment_id=shipment_id, issue_key=key, kind="wrong_document", status="open")
            db.add(issue)
        elif issue.status == "resolved":
            issue.status, issue.resolved_at = "open", None
        issue.severity, issue.values_json = "high", "[]"
        issue.note = wrong_shipment.issue_note(wrong_shipment.hold_info(doc))
        issue.document_ids_json = json.dumps([doc.id])
        db.flush()
        after = issue_dict(issue)
        if before != after:
            audit.log(db, ACTOR, "issue.create" if before is None else "issue.update", "issue", issue.id,
                      before, after)
    for issue in existing:
        if issue.kind == "wrong_document" and issue.status != "resolved" and issue.issue_key not in live:
            before = issue_dict(issue)
            issue.status, issue.resolved_at = "resolved", datetime.utcnow()
            audit.log(db, ACTOR, "issue.resolve", "issue", issue.id, before, issue_dict(issue))


def revalidate(db, shipment_id: int) -> list[m.Issue]:
    db.flush()
    shipment = db.get(m.Shipment, shipment_id)
    existing = list(db.scalars(select(m.Issue).where(m.Issue.shipment_id == shipment_id)
                               .order_by(m.Issue.id)))
    if shipment.status == "closed":
        return existing
    snapshot, documents, _ = load_snapshot(db, shipment)
    drafts = validate(snapshot)
    records, rules = incentives.load(db, shipment)
    by_key = {issue.issue_key: issue for issue in existing if issue.issue_key}
    # Older databases keyed mismatches by the participating document types.
    legacy_mismatches = {issue.field_key: issue for issue in existing if issue.kind == "mismatch"}
    pending_types = {doc.doc_type for doc in snapshot.documents if not doc.ready}
    # A replacement upload cannot resolve a finding before its fields are available.
    held = [i for i in existing if (i.status != "resolved" or i.decision_hash) and any(
        v["doc_type"] in pending_types for v in issue_dict(i)["values_json"])]
    held_ids = {i.id for i in held}
    held_mismatches = {i.field_key for i in held if i.kind == "mismatch"}
    active = set()
    for draft in drafts:
        key = draft.issue_key
        issue = by_key.get(key)
        if draft.kind == "mismatch":
            if draft.field_key in held_mismatches:
                continue
            issue = issue or legacy_mismatches.get(draft.field_key)
        active.add(key)
        before = issue_dict(issue) if issue else None
        values = [asdict(value) for value in draft.values]
        if issue is None:
            issue = m.Issue(shipment_id=shipment_id, issue_key=key, kind=draft.kind,
                            field_key=draft.field_key, status="open")
            db.add(issue)
        else:
            previous = values_hash(before["values_json"])
            received = values_hash(values)
            if _decision_unchanged(issue, before, values):
                # Retain the decision's evidence. A source that disappears temporarily
                # must still be checked against its original value if it returns.
                if issue.issue_key != key:
                    issue.issue_key = key
                    audit.log(db, ACTOR, "issue.update", "issue", issue.id, before, issue_dict(issue))
                continue
            if (issue.status == "resolved"
                    or (issue.status in ("dismissed", "pending_approval", "fix_suggested") and previous != received)):
                _cancel_approvals(db, issue)
                if issue.resolution_json:
                    accepted = db.scalar(select(m.ShipmentField).where(
                        m.ShipmentField.shipment_id == shipment_id, m.ShipmentField.field_key == issue.field_key))
                    if (accepted and accepted.status == "approved"
                            and accepted.value == before["resolution_json"]["value"]):
                        before_record = record.record_dict(accepted)
                        accepted.status = "unverified"
                        audit.log(db, ACTOR, "record.reopen", "shipment_field", accepted.id,
                                  before_record, record.record_dict(accepted))
                        record.rebuild(db, shipment_id)
                        records, rules = incentives.load(db, shipment)
                issue.status, issue.resolved_at = "open", None
                issue.resolution_json, issue.decision_hash = None, None
                issue.suggested_value = issue.suggestion_document_id = None
                issue.suggestion_reason = issue.suggestion_method = None
        issue.issue_key = key
        issue.required_doc_type = draft.required_doc_type
        issue.majority_value, issue.note, issue.severity = draft.majority_value, draft.note, draft.severity
        issue.values_json = json.dumps(values)
        issue.document_ids_json = json.dumps([value["document_id"] for value in values])
        issue.inr_impact = incentives.impact(db, shipment, draft, records, rules)
        db.flush()
        after = issue_dict(issue)
        if before != after:
            action = "issue.create" if before is None else "issue.update"
            if before and before["status"] != after["status"]:
                action = "issue.reopen"
            audit.log(db, ACTOR, action, "issue", issue.id, before, after)
    _sync_wrong_documents(db, shipment_id, existing, documents)
    for issue in existing:
        if (issue.issue_key in active or issue.status == "resolved"
                or issue.id in held_ids or issue.kind == "wrong_document"):
            continue
        before = issue_dict(issue)
        _cancel_approvals(db, issue)
        issue.status, issue.resolved_at = "resolved", datetime.utcnow()
        audit.log(db, ACTOR, "issue.resolve", "issue", issue.id, before, issue_dict(issue))
    db.flush()
    current = list(db.scalars(select(m.Issue).where(m.Issue.shipment_id == shipment_id)
                              .order_by(m.Issue.id)))
    priority.refresh(db, shipment, current, documents)
    return current
