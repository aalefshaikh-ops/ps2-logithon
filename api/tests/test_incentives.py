from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.engine.incentives import rodtep


def test_scenario_rodtep():
    now = date(2026, 12, 12)
    rule = SimpleNamespace(id=2, scheme="RoDTEP", hs_prefix="20079910", effective_from=now,
                           effective_to=None, rate_pct=".45", cap_per_unit=None,
                           note="illustrative", source_ref="scenario")
    shorter = SimpleNamespace(**(vars(rule) | {"id": 1, "hs_prefix": "2007", "rate_pct": ".3"}))
    expired = SimpleNamespace(**(vars(rule) | {"effective_to": now}))
    fx = {"USD": 84}
    trace = rodtep(24000, "USD", "20079910", now, [shorter, rule], fx)
    assert trace["rule"]["id"] == 2
    assert trace["result_inr"] == Decimal("9072.00")
    assert trace["formula"] == "24,000.00 USD × 84.00 × 0.45% = ₹9,072.00"
    lower = rodtep(21600, "USD", "20079910", now, [rule], fx)
    assert trace["result_inr"] - lower["result_inr"] == Decimal("907.20")
    assert lower["result_inr"] == Decimal("8164.80")
    for code, hs, rules in [("USD", None, [rule]), ("EUR", "20079910", [rule]),
                            ("USD", "20079910", [expired])]:
        assert rodtep(24000, code, hs, now, rules, fx)["status"] == "withheld"
    rule.cap_per_unit = 1
    assert rodtep(24000, "USD", "20079910", now, [rule], fx, quantity=60)["result_inr"] == 60
