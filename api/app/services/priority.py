"""Persist the current queue score and meaningful changes."""
import json
from collections import Counter
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from .. import audit
from .. import models as m
from ..engine.priority import score


def refresh(db, shipment, issues, documents, now=None):
    from .issues import OPEN_STATUSES, issue_dict

    active = [i for i in issues if i.status in OPEN_STATUSES]
    missing = [i for i in issues if i.kind == "missing_document" and i.status != "resolved"]
    severities = Counter(i.severity for i in active)
    counts = {key: severities[key] for key in ("high", "medium", "low")}
    exposure = sum((Decimal(str(i.inr_impact)) for i in active if i.inr_impact is not None), Decimal(0))
    focus = max((i for i in active if i.field_key and i.values_json),
                key=lambda i: (i.inr_impact or 0, {"high": 2, "medium": 1, "low": 0}[i.severity], -i.id),
                default=None)
    company = db.get(m.Company, db.get(m.Client, shipment.client_id).company_id)
    weights = json.loads(company.priority_weights_json) if company and company.priority_weights_json else {}
    snapshot = {"filing_deadline": shipment.filing_deadline, "cargo_type": shipment.cargo_type,
                "missing_documents": sorted(i.required_doc_type for i in missing if i.required_doc_type),
                "missing_regulatory": sorted(i.required_doc_type for i in missing
                                             if i.required_doc_type and i.severity == "high"),
                "open_issues": counts, "exposure_inr": exposure, "document_count": len(documents),
                "focus_issue": issue_dict(focus) if focus else None}
    result = score(snapshot, weights or {}, now or datetime.utcnow())
    before = {"score": shipment.priority_score, "level": shipment.priority_level,
              "factors": json.loads(shipment.priority_factors_json or "[]")}
    shipment.priority_score, shipment.priority_level = result["score"], result["level"]
    shipment.priority_factors_json = json.dumps(result["factors"])
    if (before["level"] != result["level"] or before["score"] is None
            or abs(before["score"] - result["score"]) >= 1):
        audit.log(db, "system:priority", "priority_changed", "shipment", shipment.id, before, result)
    return {**result, "open_issues": sum(counts.values()), "open_issues_by_severity": counts,
            "exposure_inr": exposure, "missing_documents": snapshot["missing_documents"]}


def refresh_current(db, shipment, now=None):
    issues = list(db.scalars(select(m.Issue).where(m.Issue.shipment_id == shipment.id)))
    documents = list(db.scalars(select(m.Document.id).where(m.Document.shipment_id == shipment.id)))
    return refresh(db, shipment, issues, documents, now)


def checked_documents(db, shipment_id):
    """Current documents the cross-checks use: latest extracted version per type, not held, not OTHER."""
    latest = {}
    for d in db.scalars(select(m.Document).where(
            m.Document.shipment_id == shipment_id, m.Document.status == "extracted",
            m.Document.held.is_(False), m.Document.doc_type != "OTHER")):
        if d.doc_type not in latest or (d.version, d.id) > (latest[d.doc_type].version, latest[d.doc_type].id):
            latest[d.doc_type] = d
    return len(latest)
