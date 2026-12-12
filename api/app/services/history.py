"""Read-only shipment reference, document versions and timeline."""
import json
from collections import Counter
from pathlib import Path

from sqlalchemy import and_, func, or_, select

from .. import models as m
from ..fields import FIELD_KEYS

REFERENCE_FIELDS = ("hs_code", "unit_price", "currency", "incoterm")
TITLES = {"document.upload": "Document uploaded", "document.extract": "Document extracted",
          "document.generate": "PDF generated", "extract_failed": "Extraction failed",
          "priority_changed": "Shipment priority changed", "issue.create": "Validation issue found",
          "issue.resolve": "Validation issue resolved", "issue.suggest": "Fix suggested",
          "approval.request": "Approval requested", "approval.decide": "Approval decided",
          "field.confirm": "Field confirmed"}


def reference(db, shipment):
    def fields(ship_id):
        return dict(db.execute(select(m.ShipmentField.field_key, m.ShipmentField.value)
                              .where(m.ShipmentField.shipment_id == ship_id)).all())
    current = fields(shipment.id)
    buyer = current.get("buyer_name")
    if not buyer:
        return {"buyer_name": None, "shipments": [], "flags": []}
    same_buyer = select(m.ShipmentField.shipment_id).where(m.ShipmentField.field_key == "buyer_name",
                                                         m.ShipmentField.value.collate("NOCASE") == buyer)
    history = []
    for ship in db.scalars(select(m.Shipment).where(m.Shipment.id.in_(same_buyer),
                           m.Shipment.id != shipment.id, m.Shipment.status == "closed",
                           m.Shipment.created_at < shipment.created_at)
                           .order_by(m.Shipment.created_at.desc(), m.Shipment.id.desc())):
        previous = fields(ship.id)
        history.append({"shipment_ref": ship.ref, "created_at": ship.created_at,
                        **{key: previous.get(key) for key in REFERENCE_FIELDS}})
    flags = []
    for key in REFERENCE_FIELDS:
        counts = Counter(row[key] for row in history if row[key]).most_common(2)
        if counts and (len(counts) == 1 or counts[0][1] > counts[1][1]):
            typical = counts[0][0]
            if current.get(key) and current[key] != typical:
                flags.append({"field_key": key, "current_value": current[key], "typical_value": typical})
    return {"buyer_name": buyer, "shipments": history, "flags": flags}


def versions(db, document):
    all_docs = list(db.scalars(select(m.Document).where(m.Document.shipment_id == document.shipment_id)))
    by_id = {d.id: d for d in all_docs}
    chain = {document.id}
    while True:
        related = {d.id for d in all_docs if d.supersedes_id in chain}
        related.update(by_id[i].supersedes_id for i in chain if by_id[i].supersedes_id in by_id)
        if related <= chain:
            break
        chain.update(related)
    values = {i: {} for i in chain}
    for f in db.scalars(select(m.ExtractedField).where(m.ExtractedField.document_id.in_(chain),
                                                      m.ExtractedField.normalized_value.is_not(None))):
        values[f.document_id][f.field_key] = f.normalized_value
    for event in db.scalars(select(m.AuditEvent).where(m.AuditEvent.entity == "document",
                           m.AuditEvent.entity_id.in_(chain), m.AuditEvent.action == "document.generate")):
        values[event.entity_id] = {f["field_key"]: f["value"] for f in json.loads(event.after_json)["fields"]
                                   if f["value"] is not None}
    out = []
    for d in sorted((by_id[i] for i in chain), key=lambda d: (d.version, d.id)):
        previous = values.get(d.supersedes_id, {})
        current = values[d.id]
        changes = [{"field_key": key, "before": previous.get(key), "after": current.get(key)}
                   for key in FIELD_KEYS if d.supersedes_id and d.status == "extracted"
                   and previous.get(key) != current.get(key)]
        out.append({"document_id": d.id, "doc_type": d.doc_type, "version": d.version,
                    "filename": Path(d.file_path).name.split("_", 1)[-1], "created_at": d.created_at,
                    "supersedes_id": d.supersedes_id, "changed_fields": changes})
    return out


def timeline(db, shipment_id):
    docs = select(m.Document.id).where(m.Document.shipment_id == shipment_id)
    issues = select(m.Issue.id).where(m.Issue.shipment_id == shipment_id)
    event = m.AuditEvent
    related = {
        "document": docs,
        "extracted_field": select(m.ExtractedField.id).where(m.ExtractedField.document_id.in_(docs)),
        "shipment_field": select(m.ShipmentField.id).where(m.ShipmentField.shipment_id == shipment_id),
        "issue": issues,
        "approval": select(m.Approval.id).where(m.Approval.issue_id.in_(issues)),
    }
    direct = [and_(event.entity == entity, event.entity_id.in_(ids)) for entity, ids in related.items()]
    # Record writes include shipment_id in their snapshots, including deleted fields.
    direct.extend(and_(event.entity == "shipment_field", func.json_extract(data, "$.shipment_id") == shipment_id)
                  for data in (event.before_json, event.after_json))
    events = db.scalars(select(event).where(or_(and_(event.entity == "shipment", event.entity_id == shipment_id),
                                                 *direct)))
    out = [{"type": "audit", "id": e.id, "ts": e.ts, "actor": e.actor, "action": e.action,
            "entity": e.entity, "entity_id": e.entity_id,
            "title": TITLES.get(e.action, e.action.replace(".", " ").replace("_", " ").capitalize())}
           for e in events]
    out.extend({"type": "message", "id": mrow.id, "ts": mrow.ts, "actor": mrow.direction,
                "title": f"{'Received' if mrow.direction == 'in' else 'Sent'} {mrow.channel} message",
                "body": mrow.body, "channel": mrow.channel, "attachment_document_id": mrow.attachment_document_id}
               for mrow in db.scalars(select(m.Message).where(m.Message.shipment_id == shipment_id)))
    return sorted(out, key=lambda row: (row["ts"], row["id"], row["type"]), reverse=True)
