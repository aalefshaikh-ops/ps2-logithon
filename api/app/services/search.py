"""Document full-text search and shipment record lookup."""
import json
import re
from html import escape

from sqlalchemy import and_, func, or_, select, text

from .. import models as m

OPEN_MARK, CLOSE_MARK = "\x01", "\x02"


def index_document(db, doc):
    ship = db.get(m.Shipment, doc.shipment_id)
    fields = dict(db.execute(select(m.ExtractedField.field_key, m.ExtractedField.normalized_value)
                  .where(m.ExtractedField.document_id == doc.id,
                         m.ExtractedField.normalized_value.is_not(None))).all())
    if doc.channel == "generated":
        event = db.scalar(select(m.AuditEvent).where(m.AuditEvent.entity == "document",
                          m.AuditEvent.entity_id == doc.id, m.AuditEvent.action == "document.generate"))
        if event:
            fields = {f["field_key"]: f["value"] for f in json.loads(event.after_json)["fields"] if f["value"]}
    extras = "\n".join(f"{key} {value}" for key, value in fields.items())
    db.execute(text("DELETE FROM doc_fts WHERE document_id = :d"), {"d": doc.id})
    db.execute(text("INSERT INTO doc_fts(document_id, shipment_ref, buyer, doc_type, text) "
                    "VALUES (:d, :ref, :buyer, :kind, :content)"),
               {"d": doc.id, "ref": ship.ref, "buyer": fields.get("buyer_name", ""),
                "kind": doc.doc_type, "content": "\n".join((doc.text_content or "", extras))
                .replace(OPEN_MARK, "").replace(CLOSE_MARK, "")})


def _tokens(query):
    return re.findall(r"[^\W_]+", query.casefold())


def _marked(value, tokens):
    if not tokens:
        return escape(value)
    pattern = "(" + "|".join(map(re.escape, sorted(set(tokens), key=len, reverse=True))) + ")"
    parts = re.split(pattern, value, flags=re.I)
    return "".join(f"<mark>{escape(part)}</mark>" if i % 2 else escape(part)
                   for i, part in enumerate(parts))


def search(db, q, buyer, hs, doc_type, limit):
    tokens = _tokens(q)
    if q.strip() and not tokens:
        return []
    predicates, params = [], {"limit": limit, "start": OPEN_MARK, "end": CLOSE_MARK}
    if tokens:
        predicates.append("doc_fts MATCH :terms")
        params["terms"] = " AND ".join(f'"{token}"' for token in tokens)
    if buyer:
        predicates.append("instr(lower(doc_fts.buyer), :buyer) > 0")
        params["buyer"] = buyer.casefold()
    if hs:
        predicates.append("""EXISTS (SELECT 1 FROM extracted_field f WHERE f.document_id = d.id
                           AND f.field_key = 'hs_code' AND substr(f.normalized_value, 1, length(:hs)) = :hs)""")
        params["hs"] = hs
    if doc_type:
        predicates.append("d.doc_type = :doc_type")
        params["doc_type"] = doc_type
    where = " AND ".join(predicates) or "1=1"
    snippet = ("snippet(doc_fts, -1, :start, :end, ' … ', 24)" if tokens
               else "substr(doc_fts.text, 1, 200)")
    docs = db.execute(text(f"""SELECT s.ref AS shipment_ref, d.id AS document_id, d.doc_type, d.version,
                       {snippet} AS snippet, d.created_at FROM doc_fts
                       JOIN document d ON d.id = doc_fts.document_id JOIN shipment s ON s.id = d.shipment_id
                       WHERE {where} ORDER BY d.created_at DESC, d.id DESC LIMIT :limit"""), params)
    out = []
    for doc in docs.mappings():
        safe = escape(doc["snippet"] or "").replace(OPEN_MARK, "<mark>").replace(CLOSE_MARK, "</mark>")
        out.append({**doc, "type": "document", "snippet": safe})

    if doc_type:
        return out
    filters = []
    def record_matches(field, condition):
        return select(m.ShipmentField.id).where(m.ShipmentField.shipment_id == m.Shipment.id,
                                               m.ShipmentField.field_key == field, condition).exists()
    raw_value = m.ShipmentField.value
    if buyer:
        filters.append(record_matches("buyer_name", func.lower(raw_value).contains(buyer.casefold(), autoescape=True)))
    if hs:
        filters.append(record_matches("hs_code", raw_value.startswith(hs, autoescape=True)))
    for token in tokens:
        filters.append(or_(func.lower(m.Shipment.ref).contains(token, autoescape=True),
                           func.lower(m.Shipment.product).contains(token, autoescape=True),
                           record_matches("buyer_name", func.lower(raw_value).contains(token, autoescape=True)),
                           record_matches("hs_code", raw_value.contains(token, autoescape=True))))
    shipments = db.scalars(select(m.Shipment).where(and_(True, *filters))
                           .order_by(m.Shipment.created_at.desc(), m.Shipment.id.desc()).limit(limit))
    for ship in shipments:
        name = db.scalar(select(raw_value).where(m.ShipmentField.shipment_id == ship.id,
                                                 m.ShipmentField.field_key == "buyer_name"))
        summary = " · ".join(v for v in (ship.ref, name, ship.product) if v)
        out.append({"type": "shipment", "shipment_ref": ship.ref, "document_id": None,
                    "doc_type": None, "version": None, "snippet": _marked(summary, tokens),
                    "created_at": ship.created_at.isoformat(sep=" ")})
    return sorted(out, key=lambda row: row["created_at"], reverse=True)[:limit]
