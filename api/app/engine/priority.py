"""Deterministic priority factors and escalation rules."""
from datetime import timedelta
from decimal import Decimal
from math import isfinite, log10

from ..fields import field_label

DEFAULT_WEIGHTS = {"deadline": .30, "missing_docs": .25, "compliance": .20, "exposure": .15, "cargo": .10}
CARGO = {"pharma": 90, "chemicals": 80, "food": 70, "perishable": 70, "electronics": 50}
LEVELS = ("P0", "P1", "P2", "P3")


def score(snapshot, weights, now):
    deadline = snapshot["filing_deadline"]
    hours = (deadline - now).total_seconds() / 3600 if deadline else None
    missing = snapshot["missing_documents"]
    regulatory = snapshot["missing_regulatory"]
    counts = snapshot["open_issues"]
    exposure = snapshot["exposure_inr"]
    cargo = snapshot["cargo_type"]
    deadline_risk = 20 if hours is None else next((value for threshold, value in
        ((24, 100), (48, 75), (72, 50), (168, 25)) if hours <= threshold), 10)
    values = {
        "deadline": ("Filing deadline", deadline_risk,
                     "No filing deadline" if hours is None else f"{hours:.1f} hours to filing"),
        "missing_docs": ("Missing documents", 100 if regulatory else 60 if missing else 0,
                         ", ".join(missing) or "Required documents present"),
        "compliance": ("Compliance", min(100, counts["high"] * 40 + counts["medium"] * 15 + counts["low"] * 5),
                       f'{counts["high"]} high, {counts["medium"]} medium, {counts["low"]} low'),
        "exposure": ("Incentive exposure", min(100, 25 * log10(1 + float(exposure))), f"₹{exposure:,.2f}"),
        "cargo": ("Cargo sensitivity", CARGO.get(cargo, 30), cargo),
    }
    configured = {key: weights.get(key, default) for key, default in DEFAULT_WEIGHTS.items()}
    if (any(not isinstance(v, (int, float)) or not isfinite(v) or v < 0 for v in configured.values())
            or not sum(configured.values())):
        configured = DEFAULT_WEIGHTS
    total_weight = sum(configured.values())
    factors = [{"key": key, "label": label, "value": round(value, 2),
                "weight": configured[key] / total_weight,
                "contribution": round(value * configured[key] / total_weight, 2), "detail": detail}
               for key, (label, value, detail) in values.items()]
    raw = sum(value[1] * configured[key] / total_weight for key, value in values.items())
    level = next(level for threshold, level in zip((80, 60, 35, 0), LEVELS) if raw >= threshold)
    override = None
    if regulatory:
        override = {"rule": "missing_regulatory_document", "min_level": "P1",
                    "reason": "A required regulatory document is missing"}
    if hours is not None and hours < 24 and counts["high"]:
        override = {"rule": "imminent_deadline_high_issue", "min_level": "P0",
                    "reason": "Filing is due in under 24 hours with an open high issue"}
    if override:
        level = min(level, override["min_level"])
    top = max(factors, key=lambda factor: factor["contribution"])["key"]
    focus = snapshot.get("focus_issue")
    action = "Review filing readiness"
    if regulatory:
        action = f"Obtain {regulatory[0].replace('_', ' ').title()}"
    elif missing and (top in {"missing_docs", "deadline"} or not snapshot["document_count"]):
        action = "Upload documents" if not snapshot["document_count"] else f"Obtain {missing[0]}"
    elif focus and (top in {"compliance", "exposure"} or override):
        field = field_label(focus["field_key"])
        sources = " vs ".join(v["doc_type"] for v in focus["values_json"] if v["value"] is not None)
        action = (f"Resolve {field} conflict {sources}".rstrip() if focus["kind"] == "mismatch"
                  else f"Confirm {field} on {focus['values_json'][0]['doc_type']}")
        if focus["inr_impact"]:
            action += f" (₹{Decimal(str(focus['inr_impact'])):,.2f} incentive impact)"
    escalate = now + timedelta(hours={"P0": 1, "P1": 4, "P2": 24, "P3": 72}[level])
    return {"score": round(raw, 2), "level": level, "factors": factors, "override": override,
            "next_action": action, "responsible": "Export desk",
            "escalate_by": min(escalate, max(now, deadline)) if deadline else escalate}
