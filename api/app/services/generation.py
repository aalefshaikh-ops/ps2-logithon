"""Evaluate required fields and capture their provenance for generation."""
from pathlib import Path

from sqlalchemy import select

from .. import models as m
from ..fields import REQUIRED_FIELDS
from ..generate.pdf import TITLES
from .issues import OPEN_STATUSES


def readiness(db, shipment_id):
    records = {r.field_key: r for r in db.scalars(select(m.ShipmentField).where(
        m.ShipmentField.shipment_id == shipment_id))}
    blocked = {}
    for issue in db.scalars(select(m.Issue).where(m.Issue.shipment_id == shipment_id,
                          m.Issue.status.in_(OPEN_STATUSES), m.Issue.kind.in_(("mismatch", "missing_field")))):
        blocked.setdefault(issue.field_key, []).append(issue.id)
    result = {}
    for doc_type in TITLES:
        required = REQUIRED_FIELDS[doc_type]
        fields = []
        for key in required:
            row = records.get(key)
            source = db.get(m.Document, row.source_document_id) if row and row.source_document_id else None
            fields.append({"field_key": key, "value": row.value if row else None,
                           "status": row.status if row else "unverified",
                           "source_document": {"document_id": source.id, "doc_type": source.doc_type,
                                               "filename": Path(source.file_path).name.split("_", 1)[-1]}
                           if source else None,
                           "issue_ids": blocked.get(key, [])})
        missing = [f["field_key"] for f in fields if not f["value"]]
        blocking = [key for key in required if key in blocked]
        result[doc_type] = {"ready": not (missing or blocking), "fields": fields,
                            "missing": missing, "blocked": blocking}
    return result
