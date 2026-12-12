"""Read-only shipment reference, document versions and timeline."""
import json
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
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


MONEY_KEYS = {"fob_value", "total_value", "unit_price"}
_PATH_KEYS = {"file_path", "path"}


def field_label(key):
    label = key.replace("_kg", " (kg)").replace("_", " ").capitalize()
    return label.replace("Hs ", "HS ").replace("Fob ", "FOB ").replace(" iec", " IEC")


def scrub(value):
    """Drop file-path keys and reduce any absolute path in a string to its file name (no server paths leak)."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in _PATH_KEYS}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, str) and re.match(r"^(/|[A-Za-z]:\\)[^\n]*[/\\][^/\\\n]+$", value):
        return re.split(r"[/\\]", value)[-1]
    return value


def _parse(raw):
    try:
        return scrub(json.loads(raw)) if raw else None
    except (TypeError, ValueError):
        return None


def _show(key, value):
    if value in (None, ""):
        return "none"
    if key in MONEY_KEYS:
        try:
            return f"{Decimal(str(value)):,.2f}"
        except InvalidOperation:
            pass
    return str(value)


def _change(key, before, after):
    return f"{field_label(key)}: {_show(key, before)} → {_show(key, after)}"


def summarize(action, actor, before, after):
    """One short human line per audit event, built only from the event's own before/after."""
    b, a = before or {}, after or {}
    if not isinstance(b, dict) or not isinstance(a, dict):
        return None
    who = actor or "system"
    if action in ("record.upsert", "record.approve", "record.reopen") and a.get("field_key"):
        how = {"record.approve": f"approved by {who}", "record.reopen": "reopened",
               "record.upsert": "from extracted documents"}[action]
        key, was, now = a["field_key"], _show(a["field_key"], b.get("value")), _show(a["field_key"], a.get("value"))
        if was == now:  # only the source document / status changed, not the value
            return f"{field_label(key)}: {now} unchanged ({how})"
        if was == "none":
            return f"{field_label(key)} set to {now} ({how})"
        return f"{field_label(key)}: {was} → {now} ({how})"
    if action == "record.remove" and b.get("field_key"):
        return f"{field_label(b['field_key'])} removed from the record: {_show(b['field_key'], b.get('value'))}"
    if action in ("issue.create", "issue.resolve", "issue.reopen", "issue.pending_approval"):
        what = field_label(a["field_key"]) if a.get("field_key") else (a.get("required_doc_type") or "document")
        kind = (a.get("kind") or "issue").replace("_", " ")
        verb = {"issue.create": "found", "issue.resolve": "resolved", "issue.reopen": "reopened",
                "issue.pending_approval": "sent for approval"}[action]
        extra = f" ({a['severity']})" if action == "issue.create" and a.get("severity") else ""
        return f"{what} {kind} {verb}{extra}"
    if action == "issue.suggest":
        field = field_label(a["field_key"]) if a.get("field_key") else "issue"
        return f"{field}: suggested {_show(a.get('field_key') or '', a.get('suggested_value'))} ({a.get('suggestion_method') or 'rule'})"
    if action == "issue.dismiss":
        return f"Issue dismissed by {who}: {a.get('reason') or 'no reason given'}"
    if action == "approval.request" and a.get("field_key"):
        return f"Approval requested: {_change(a['field_key'], a.get('before_value'), a.get('after_value'))}"
    if action == "approval.decide" and a.get("field_key"):
        note = f" — {a['note']}" if a.get("note") else ""
        return f"Approval {a.get('status')}: {_change(a['field_key'], a.get('before_value'), a.get('after_value'))} (by {who}){note}"
    if action == "field.confirm" and a.get("field_key"):
        return f"{field_label(a['field_key'])} confirmed: {_show(a['field_key'], a.get('normalized') or a.get('normalized_value') or a.get('raw'))} (by {who})"
    if action == "document.upload":
        return f"Uploaded {a.get('filename', 'a file')} as {a.get('doc_type', 'document')} v{a.get('version', 1)}"
    if action == "document.extract":
        count = len([f for f in a.get("fields", []) if f.get("normalized") is not None or f.get("raw") is not None])
        return f"Extraction finished: {count} values read{' (cached result)' if a.get('cache_hit') else ''}"
    if action == "document.generate":
        return f"{a.get('doc_type')} PDF generated, v{a.get('version')}{' as a watermarked draft' if a.get('force') else ''}"
    if action == "priority_changed":
        def level(x):
            return "unranked" if x.get("score") is None else f"{x.get('level')} {x['score']:.2f}"
        return f"Priority {level(b)} → {level(a)}"
    if action == "document.queue":
        return "Queued for extraction"
    if action == "document.extract_start":
        return "Extraction started"
    if action == "shipment.status" and a.get("status"):
        return f"Shipment status: {b.get('status', '?')} → {a['status']}"
    if action == "document.override_type" and a.get("doc_type"):
        return f"Document type changed {b.get('doc_type')} → {a['doc_type']}"
    return None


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
    out = []
    for e in events:
        before, after = _parse(e.before_json), _parse(e.after_json)
        title = TITLES.get(e.action, e.action.replace(".", " ").replace("_", " ").capitalize())
        out.append({"type": "audit", "id": e.id, "ts": e.ts, "actor": e.actor, "action": e.action,
                    "entity": e.entity, "entity_id": e.entity_id, "title": title,
                    "summary": summarize(e.action, e.actor, before, after) or title,
                    "before": before, "after": after})
    out.extend({"type": "message", "id": mrow.id, "ts": mrow.ts, "actor": mrow.direction,
                "title": f"{'Received' if mrow.direction == 'in' else 'Sent'} {mrow.channel} message",
                "summary": (mrow.body or "")[:140] or None, "before": None, "after": None,
                "body": mrow.body, "channel": mrow.channel, "attachment_document_id": mrow.attachment_document_id}
               for mrow in db.scalars(select(m.Message).where(m.Message.shipment_id == shipment_id)))
    return sorted(out, key=lambda row: (row["ts"], row["id"], row["type"]), reverse=True)
