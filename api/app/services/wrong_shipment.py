"""Deterministic wrong-shipment detection. No model involved; identity fields are compared in code."""
import json
import re
from datetime import datetime, timedelta

from rapidfuzz.fuzz import token_set_ratio
from sqlalchemy import select

from .. import audit
from .. import models as m

REF = re.compile(r"\bSHP-\d{4}\b", re.I)
# strongest first; used to order the reasons shown to the desk and the client
PHRASE = {"ref": "shipment reference", "seller_iec": "exporter IEC", "seller_name": "exporter name",
          "invoice_no": "invoice number", "po_no": "PO number", "hs_code": "product", "buyer_name": "buyer"}
COMPARED = ("seller_iec", "seller_name", "invoice_no", "po_no", "hs_code", "buyer_name")
CONFIRM_WINDOW = timedelta(hours=24)


def _cap(text):
    return text[0].upper() + text[1:]


def _norm(key, value):
    value = str(value)
    if key == "seller_iec":
        return re.sub(r"\D", "", value)
    if key == "hs_code":
        return re.sub(r"\D", "", value)[:2]
    return re.sub(r"[^\w]+", " ", value.casefold()).strip()


def _same(key, a, b):
    a, b = _norm(key, a), _norm(key, b)
    if not a or not b:
        return True  # nothing to compare
    if key in ("seller_name", "buyer_name"):
        return token_set_ratio(a, b) >= 90
    return a == b


def _fields(db, shipment_id, exclude=None, held=False):
    rows = db.execute(select(m.ExtractedField.field_key, m.ExtractedField.normalized_value, m.Document.id)
                      .join(m.Document).where(
        m.Document.shipment_id == shipment_id, m.Document.channel != "generated",
        m.Document.doc_type != "OTHER", m.Document.held.is_(held),
        m.ExtractedField.normalized_value.is_not(None)))
    out = {}
    for key, value, did in rows:
        if did != exclude:
            out.setdefault(key, []).append(value)
    return out


def hold_info(doc) -> dict | None:
    return json.loads(doc.hold_json) if doc.hold_json else None


def assess(db, doc) -> dict | None:
    """Return the hold description for a suspected wrong-shipment document, else None."""
    info = hold_info(doc)
    if info and info.get("cleared_by"):
        return None
    if doc.doc_type == "OTHER" or doc.channel == "generated":
        return None
    shipment = db.get(m.Shipment, doc.shipment_id)
    new = {}
    for f in db.scalars(select(m.ExtractedField).where(m.ExtractedField.document_id == doc.id,
                                                       m.ExtractedField.normalized_value.is_not(None))):
        new[f.field_key] = f.normalized_value
    target = _fields(db, doc.shipment_id, exclude=doc.id)
    refs = {r.upper() for r in REF.findall(doc.text_content or "")}
    codes = []
    # only shipments that use the SHP-nnnn scheme can be told apart by reference text
    if refs and REF.fullmatch(shipment.ref) and shipment.ref.upper() not in refs:
        codes.append("ref")
    for key in COMPARED:
        if key in new and target.get(key) and not any(_same(key, new[key], t) for t in target[key]):
            codes.append(key)
    iec_differs = "seller_iec" in codes
    disagree = [c for c in codes if c != "ref"]
    if not ("ref" in codes or iec_differs or len(disagree) >= 3):
        return None
    desk = {"ref": f"Document text names {', '.join(sorted(refs))}",
            "seller_iec": f"Exporter IEC {new.get('seller_iec')} differs from this shipment"}
    reasons = [desk.get(c, f"{_cap(PHRASE[c])} differs from this shipment ({new.get(c)})") for c in codes]
    return {"codes": codes, "reasons": reasons, "likely_match": _likely(db, doc, shipment, new, refs),
            "cleared_by": None}


def _likely(db, doc, shipment, new, refs):
    scores = {}
    ships = {s.id: s for s in db.scalars(select(m.Shipment).where(m.Shipment.id != shipment.id))}
    for s in ships.values():
        if s.ref.upper() in refs:
            scores[s.id] = scores.get(s.id, 0) + 6  # an explicit reference outranks shared identifiers
    for key, weight in (("seller_iec", 3), ("invoice_no", 2), ("po_no", 1)):
        if key not in new:
            continue
        for sid in ships:
            if any(_norm(key, v) == _norm(key, new[key]) for v in _fields(db, sid).get(key, [])):
                scores[sid] = scores.get(sid, 0) + weight
    if not scores or max(scores.values()) < 2:
        return None
    best = ships[max(scores, key=lambda sid: (scores[sid], -sid))]
    client = db.get(m.Client, best.client_id)
    return {"shipment_id": best.id, "ref": best.ref, "client_id": best.client_id,
            "client_name": client.name if client else None,
            "same_client": best.client_id == shipment.client_id}


def apply_hold(db, doc, info):
    doc.held, doc.hold_json = True, json.dumps(info)
    doc.progress = "Held: may belong to a different shipment"
    audit.log(db, "system:wrong_shipment", "document.hold", "document", doc.id, None,
              {"reasons": info["reasons"], "likely_match": info["likely_match"]})


CLIENT_ORDER = ("seller_iec", "hs_code", "seller_name", "invoice_no", "po_no", "buyer_name")


def _phrase(codes):
    names = [PHRASE[c] for c in CLIENT_ORDER if c in codes][:2]
    if not names:
        return "it names a different shipment"
    return " and ".join(names) + " differ"


def issue_note(info) -> str:
    """Safe for clients: no values, no other shipment."""
    return "; ".join(_cap(PHRASE[c]) + (" differs" if c != "ref" else " names another shipment")
                     for c in info["codes"][:3])


def client_message(db, doc) -> str:
    info, ship = hold_info(doc), db.get(m.Shipment, doc.shipment_id)
    label = "invoice" if doc.doc_type == "CI" else "document"
    text = (f"This {label} doesn't seem to match {ship.ref} ({_phrase(info['codes'])}). "
            "Please check you sent the right file, or reply CONFIRM to use it anyway.")
    match = info.get("likely_match")
    if match and match["same_client"]:
        text += f" It looks like it belongs to {match['ref']}."
    return text


def clear_hold(db, doc, actor, how="use_anyway"):
    """Un-hold a document so it takes part in validation again."""
    from .. import documents, record
    from . import issues
    info = hold_info(doc) or {}
    info.update(cleared_by=actor, cleared_at=datetime.utcnow().isoformat(), cleared_how=how)
    doc.held, doc.hold_json = False, json.dumps(info)
    doc.progress = "Extraction complete"
    audit.log(db, actor, "document.hold_clear", "document", doc.id, {"held": True}, {"held": False, "how": how})
    db.flush()
    documents.refresh_vision_evidence(db, doc.shipment_id)
    record.rebuild(db, doc.shipment_id)
    issues.revalidate(db, doc.shipment_id)


def move(db, doc, actor):
    """Re-parent to the likely match when it belongs to the same client."""
    from .. import documents, record
    from . import issues, search
    info = hold_info(doc)
    match = info and info.get("likely_match")
    if not match or not match["same_client"]:
        raise ValueError("No same-client match to move to")
    target = db.get(m.Shipment, match["shipment_id"])
    if db.scalar(select(m.Document.id).where(m.Document.shipment_id == target.id,
                                             m.Document.sha256 == doc.sha256)):
        raise ValueError("The target shipment already has this file")
    source = doc.shipment_id
    doc.shipment_id = target.id
    documents.set_type(db, doc, doc.doc_type)
    info.update(cleared_by=actor, cleared_at=datetime.utcnow().isoformat(), cleared_how="moved")
    doc.held, doc.hold_json, doc.progress = False, json.dumps(info), "Extraction complete"
    audit.log(db, actor, "document.move", "document", doc.id, {"shipment_id": source},
              {"shipment_id": target.id, "ref": target.ref})
    db.flush()
    search.index_document(db, doc)
    for sid in (source, target.id):
        documents.refresh_vision_evidence(db, sid)  # the peer set changed on both shipments
        record.rebuild(db, sid)
        issues.revalidate(db, sid)
    return target


def pending_for_client(db, client_id):
    since = datetime.utcnow() - CONFIRM_WINDOW
    return db.scalar(select(m.Document).join(m.Shipment).where(
        m.Shipment.client_id == client_id, m.Document.held.is_(True), m.Document.created_at >= since)
        .order_by(m.Document.id.desc()))
