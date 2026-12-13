"""Plain-text shipment report. Every line is built from DB facts in code; no LLM text."""
import textwrap
from datetime import datetime
from collections import Counter

from sqlalchemy import select

from .. import models as m
from ..agent import handler
from ..fields import document_label, field_label
from . import incentives, issues as issue_service

WIDTH = 80
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _wrap(text, indent=""):
    return textwrap.wrap(text, WIDTH, initial_indent=indent, subsequent_indent=indent + "  ") or [indent]


def _ascii(text):
    for old, new in (("₹", "INR "), ("×", "x"), ("—", "-"), ("–", "-"), ("…", "...")):
        text = text.replace(old, new)
    return text.encode("ascii", "replace").decode()


def _agree(row, majority):
    values = [v["value"] for v in row["values_json"]]
    return f"{values.count(majority)} of {len(values)} documents agree" if majority else None


def build_report_text(db, shipment, now=None):
    now = now or datetime.utcnow()
    client = db.get(m.Client, shipment.client_id)
    rows = [issue_service.issue_dict(i) for i in db.scalars(select(m.Issue).where(
        m.Issue.shipment_id == shipment.id).order_by(m.Issue.id))]
    active = [r for r in rows if r["status"] in issue_service.OPEN_STATUSES]
    resolved = [r for r in rows if r["status"] == "resolved"]
    active.sort(key=lambda r: (SEVERITY_ORDER.get(r["severity"], 3), r["id"]))
    ports = " -> ".join(p for p in (shipment.origin_port, shipment.dest_port) if p) or "not set"
    deadline = handler.deadline_text(shipment.filing_deadline, now) or "not set"
    out = ["EXPORTALPHA SHIPMENT REPORT", "=" * 27, f"Shipment : {shipment.ref}",
           f"Client   : {client.name if client else shipment.client_id}",
           f"Cargo    : {shipment.cargo_type}" + (f" ({shipment.product})" if shipment.product else ""),
           f"Route    : {ports}", f"Deadline : {deadline}",
           f"Generated: {(now + handler.IST).strftime('%d %b %Y, %H:%M')} IST", ""]

    counts = Counter(r["severity"] for r in active)
    out += [f"OPEN ISSUES ({len(active)}" + "".join(f", {counts[k]} {k}" for k in SEVERITY_ORDER if counts[k]) + ")",
            "-" * 40]
    for r in active:
        if r["kind"] == "missing_document":
            out += _wrap(f"[{r['severity']}] Missing document: {document_label(r['required_doc_type'])}")
            continue
        out += _wrap(f"[{r['severity']}] {field_label(r['field_key']) if r['field_key'] else r['kind']}")
        for v in r["values_json"]:
            out += _wrap(f"{v['doc_type']}: {handler._value(r['field_key'], v['value'])}", "    ")
        note = _agree(r, r["majority_value"])
        if note:
            out += _wrap(f"{note} on {handler._value(r['field_key'], r['majority_value'])}", "    ")
        if r["suggested_value"]:
            out += _wrap(f"Suggested value: {handler._value(r['field_key'], r['suggested_value'])}", "    ")
    out += ["  None."] if not active else []
    out.append("")

    out += [f"RESOLVED ISSUES ({len(resolved)})", "-" * 40]
    out += [f"  {document_label(r['required_doc_type']) if r['kind'] == 'missing_document' else field_label(r['field_key'])}"
            for r in resolved] or ["  None."]
    missing = [document_label(r["required_doc_type"]) for r in active if r["kind"] == "missing_document"]
    out += ["", "MISSING DOCUMENTS", "-" * 40, *(f"  {name}" for name in missing or ["None."])]

    trace = incentives.shipment_incentives(db, shipment, issue_service.OPEN_STATUSES)["primary"]
    out += ["", "RODTEP INCENTIVE (ESTIMATE)", "-" * 40]
    if trace["status"] == "ok" and trace.get("result_inr") is not None:
        out += [f"  Estimate: INR {trace['result_inr']:,.2f}", *_wrap(f"Formula : {trace['formula']}", "  ")]
        rule = trace.get("rule") or {}
        if rule.get("source_ref"):
            out += _wrap(f"Rule source: {rule['source_ref']}", "  ")
    else:
        out += _wrap(f"withheld: {trace.get('reason') or 'inputs are not confirmed'}", "  ")
    out += ["  Estimate only - verify before filing.", "", "NEXT ACTION", "-" * 40]
    todo = handler.to_send(db, [i for i in db.scalars(select(m.Issue).where(
        m.Issue.shipment_id == shipment.id, m.Issue.status.in_(issue_service.OPEN_STATUSES)))])
    out += _wrap(todo[0], "  ") if todo else ["  Nothing needed from the client."]
    return _ascii("\n".join(out)) + "\n"
