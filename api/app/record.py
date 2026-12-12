"""Materialize the shipment record from eligible document fields."""
from collections import defaultdict

from sqlalchemy import select

from . import audit
from . import models as m
from .engine.confidence import THRESHOLD

PRECEDENCE = {kind: i for i, kind in enumerate(("CI", "PO", "SI", "PL", "SB"))}


def record_dict(row: m.ShipmentField) -> dict:
    return {c.name: getattr(row, c.name) for c in m.ShipmentField.__table__.columns}


def rebuild(db, shipment_id: int) -> None:
    db.flush()
    candidates = defaultdict(list)
    observed = defaultdict(set)
    rows = db.execute(select(m.ExtractedField, m.Document).join(m.Document).where(
        m.Document.shipment_id == shipment_id, m.ExtractedField.normalized_value.is_not(None),
        m.Document.channel != "generated", m.Document.doc_type != "OTHER",
        m.Document.held.is_(False)))
    pairs = list(rows)
    latest = {}
    for field, doc in pairs:
        latest[doc.doc_type] = max(latest.get(doc.doc_type, (0, 0)), (doc.version, doc.id))
    for field, doc in pairs:
        if (doc.version, doc.id) != latest.get(doc.doc_type):
            continue
        observed[field.field_key].add(field.normalized_value.casefold())
        # Legacy S1 model scores alone do not qualify as measured confidence.
        if field.verified_by or (field.confidence_detail and field.confidence >= THRESHOLD):
            candidates[field.field_key].append((field, doc))
    existing = {row.field_key: row for row in db.scalars(select(m.ShipmentField).where(
        m.ShipmentField.shipment_id == shipment_id))}
    for key in sorted(existing.keys() | candidates.keys()):
        row = existing.get(key)
        if row and row.status == "approved":
            continue
        before = record_dict(row) if row else None
        choices = candidates[key]
        if not choices:
            audit.log(db, "system", "record.remove", "shipment_field", row.id, before)
            db.delete(row)
            continue
        field, doc = min(choices, key=lambda pair: (PRECEDENCE.get(pair[1].doc_type, len(PRECEDENCE)),
                                                   -pair[1].version, -pair[1].id))
        confirmed = any(f.verified_by and f.normalized_value.casefold() == field.normalized_value.casefold()
                        for f, _ in choices)
        status = "verified" if confirmed or len(observed[key]) == 1 else "unverified"
        values = {"value": field.normalized_value, "source_document_id": doc.id,
                  "status": status, "updated_by": "user" if confirmed else "system"}
        if row and all(getattr(row, k) == v for k, v in values.items()):
            continue
        if not row:
            row = m.ShipmentField(shipment_id=shipment_id, field_key=key)
            db.add(row)
        for name, value in values.items():
            setattr(row, name, value)
        db.flush()
        audit.log(db, "system", "record.upsert", "shipment_field", row.id, before, record_dict(row))
