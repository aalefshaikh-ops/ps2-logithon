"""Scenario RoDTEP calculation. All arithmetic stays in Decimal until presentation."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

Trace = dict


def decimal(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() else None
    except InvalidOperation:
        return None


def rupees(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def withheld(reason: str, inputs=()) -> Trace:
    return {"status": "withheld", "inputs": list(inputs), "fx": None, "rule": None,
            "formula": None, "result_inr": None, "reason": reason}


def rodtep(fob_value, currency, hs_code, on_date: date, rules, fx, *,
           quantity=None, inputs=(), conflict=False, round_result=True) -> Trace:
    if conflict:
        return withheld("FOB conflict between documents", inputs)
    fob = decimal(fob_value)
    if fob is None or fob <= 0:
        return withheld("A positive FOB value is required", inputs)
    if not hs_code or not re.fullmatch(r"[0-9]{8}", str(hs_code)):
        return withheld("An eight-digit HS code is required", inputs)
    code = (currency or "").upper()
    rate = decimal(fx.get(code))
    if rate is None or rate <= 0:
        return withheld(f"No illustrative FX rate for {code or 'the shipment currency'}", inputs)
    matching = [r for r in rules if r.scheme.casefold() == "rodtep" and str(hs_code).startswith(r.hs_prefix)]
    active = [r for r in matching if r.effective_from <= on_date
              and (r.effective_to is None or on_date < r.effective_to)]
    if not active:
        reason = "No matching RoDTEP rule" if not matching else "No matching RoDTEP rule in effect on the calculation date"
        return withheld(reason, inputs)
    rule = max(active, key=lambda r: (len(r.hs_prefix), r.effective_from, r.id))
    pct = decimal(rule.rate_pct)
    if pct is None or pct < 0:
        return withheld("The matching rule has no valid rate", inputs)
    amount = fob * rate * pct / 100
    count, cap = decimal(quantity), decimal(rule.cap_per_unit)
    note = rule.note
    expression = f"{fob:,.2f} {code} × {rate:,.2f} × {pct:.2f}%"
    if cap is not None and count is not None and count > 0:
        maximum = cap * count
        amount = min(amount, maximum)
        expression = f"min({expression}, ₹{cap} × {count})"
        note = f"{note + '. ' if note else ''}Per-unit cap checked against quantity {count}."
    elif cap is not None:
        note = f"{note + '. ' if note else ''}Per-unit cap could not be checked without quantity."
    result = rupees(amount) if round_result else amount
    return {"status": "ok", "inputs": list(inputs), "fx": {"pair": f"{code}/INR", "rate": rate,
            "note": "illustrative"}, "rule": {"id": rule.id, "scheme": rule.scheme,
            "hs_prefix": rule.hs_prefix, "rate_pct": pct, "effective_from": rule.effective_from,
            "source_ref": rule.source_ref, "note": note},
            "formula": f"{expression} = ₹{result:,.2f}", "result_inr": result}
