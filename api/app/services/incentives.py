"""Resolve shipment and document inputs for the scenario trace."""
import json
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from .. import models as m
from ..config import settings
from ..engine.incentives import active_rule, cap_basis, matching_rules, rodtep, rupees, withheld
from ..fields import field_label


def load(db, shipment):
    records = {r.field_key: r for r in db.scalars(select(m.ShipmentField).where(
        m.ShipmentField.shipment_id == shipment.id))}
    rules = list(db.scalars(select(m.RuleVersion)))
    return records, rules


def _trace(db, shipment, records, rules, field="fob_value", candidate=None, *, conflict=False, disputed=(), round_result=True):
    source_fields = {}
    if candidate and candidate.get("document_id"):
        source_fields = {f.field_key: f.normalized_value for f in db.scalars(select(m.ExtractedField).where(
            m.ExtractedField.document_id == candidate["document_id"], m.ExtractedField.normalized_value.is_not(None)))}
    inputs = []
    def take(key, default=None):
        record = records.get(key)
        source_id = record.source_document_id if record else None
        status = record.status if record else None
        value = record.value if record else default
        if candidate is not None and key == field:
            value = candidate["value"]
            source_id, status = candidate.get("document_id"), None
        elif key == "currency" and key in source_fields:
            value, source_id, status = source_fields[key], candidate["document_id"], None
        doc = db.get(m.Document, source_id) if source_id else None
        inputs.append({"field": key, "value": value, "currency": None, "source_document_id": source_id,
                       "doc_type": doc.doc_type if doc else None, "shipment_field_status": status})
        return value
    amount = take(field)
    currency = take("currency", shipment.currency)
    hs = take("hs_code")
    inputs[0]["currency"] = currency
    on_date = shipment.filing_deadline.date() if shipment.filing_deadline else datetime.utcnow().date()
    rule = active_rule(matching_rules(hs, rules), on_date)
    basis = cap_basis(rule)
    basis_value = take(basis)
    required = {field, "fob_value", "currency", "hs_code"}
    if rule and rule.cap_per_unit is not None:
        required.add(basis)
    blocked = required.intersection(disputed)
    if blocked and not conflict:
        labels = ", ".join(field_label(key) for key in sorted(blocked))
        return withheld(f"Unresolved issues on calculation inputs: {labels}", inputs)
    return rodtep(amount, currency, hs, on_date, rules, {"USD": settings.usd_inr, "INR": Decimal(1)},
                  quantity=basis_value if basis == "quantity" else None,
                  net_weight_kg=basis_value if basis == "net_weight_kg" else None,
                  inputs=inputs, conflict=conflict, round_result=round_result,
                  fx_note=settings.usd_inr_source)


def _amount_field(shipment, records):
    if records.get("fob_value") and records["fob_value"].value:
        return "fob_value"
    incoterm = records.get("incoterm")
    return "total_value" if (incoterm.value if incoterm else shipment.incoterm or "").upper() == "FOB" else "fob_value"


def impact(db, shipment, draft, records, rules):
    if draft.kind != "mismatch" or draft.field_key != _amount_field(shipment, records):
        return None
    traces = [_trace(db, shipment, records, rules, draft.field_key,
                     {"value": v.value, "document_id": v.document_id}, round_result=False) for v in draft.values]
    if not traces or any(t["status"] != "ok" for t in traces):
        return None
    amounts = [t["result_inr"] for t in traces]
    return float(rupees(max(amounts) - min(amounts)))


def _open_issues(db, shipment, active_statuses):
    return list(db.scalars(select(m.Issue).where(m.Issue.shipment_id == shipment.id,
                           m.Issue.status.in_(active_statuses), m.Issue.field_key.is_not(None))))


def shipment_incentives(db, shipment, active_statuses):
    records, rules = load(db, shipment)
    field = _amount_field(shipment, records)
    record = records.get(field)
    open_issues = _open_issues(db, shipment, active_statuses)
    issue = next((row for row in open_issues if row.kind == "mismatch" and row.field_key == field), None)
    if issue is None and (record is None or record.status != "verified"):
        issue = db.scalar(select(m.Issue).where(m.Issue.shipment_id == shipment.id,
                          m.Issue.kind == "mismatch", m.Issue.field_key == field, m.Issue.status == "dismissed"))
    out = {"primary": _trace(db, shipment, records, rules, field, conflict=bool(issue),
                            disputed={row.field_key for row in open_issues})}
    if issue:
        # FOB previews can use an available HS code even when another document omits it.
        disputed = {row.field_key for row in open_issues if row.field_key != field
                    and (row.field_key != "hs_code" or row.kind != "missing_field")}
        out["candidates"] = [_trace(db, shipment, records, rules, field, value, disputed=disputed)
                             for value in json.loads(issue.values_json or "[]")]
    return out


def simulate(db, shipment, value, active_statuses=("open", "fix_suggested", "pending_approval")):
    """Scenario trace for `value` plus delta_inr against the current primary trace (null while it is withheld)."""
    records, rules = load(db, shipment)
    disputed = {row.field_key for row in _open_issues(db, shipment, active_statuses)}
    trace = _trace(db, shipment, records, rules, candidate={"value": value}, disputed=disputed)
    current = shipment_incentives(db, shipment, active_statuses)["primary"]
    both_ok = trace["status"] == "ok" and current["status"] == "ok"
    trace["delta_inr"] = float(rupees(trace["result_inr"] - current["result_inr"])) if both_ok else None
    return trace
