from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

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


def _rule(hs, cap="10"):
    return SimpleNamespace(id=1, scheme="RoDTEP", hs_prefix=hs, effective_from=date(2024, 10, 10), effective_to=None,
                           rate_pct="2.4", cap_per_unit=cap, cap_uqc=None, note="n", source_ref="s")


@pytest.mark.parametrize("on_date", [date(2026, 2, 23), date(2026, 3, 1)])
def test_half_cap_applies_above_chapter_24_during_reduction(on_date):
    trace = rodtep(10000, "USD", "30049099", on_date, [_rule("3004", cap=None)], {"USD": 92})
    assert trace["rule"]["rate_pct"] == Decimal("1.2")  # 2.4 x 0.5
    assert trace["result_inr"] == Decimal("11040.00") and "50% cap applied (DGFT 23-02-2026)" in trace["rule"]["note"]
    capped = rodtep(10000, "USD", "30049099", on_date, [_rule("3004")], {"USD": 92}, quantity=100)
    assert capped["result_inr"] == Decimal("500.00")  # cap 10 x 0.5 x 100 units


@pytest.mark.parametrize("on_date", [date(2026, 2, 22), date(2026, 3, 1), date(2026, 12, 12)])
def test_chapter_20_unaffected_by_half_cap(on_date):
    trace = rodtep(10000, "USD", "20079910", on_date, [_rule("2007", cap=None)], {"USD": 92})
    assert trace["rule"]["rate_pct"] == Decimal("2.4") and trace["result_inr"] == Decimal("22080.00")
    assert "50%" not in (trace["rule"]["note"] or "")


@pytest.mark.parametrize("on_date", [date(2026, 2, 22), date(2026, 3, 23), date(2026, 12, 12)])
def test_half_cap_not_applied_outside_reduction_window(on_date):
    trace = rodtep(10000, "USD", "30049099", on_date, [_rule("3004", cap=None)], {"USD": 92})
    assert trace["rule"]["rate_pct"] == Decimal("2.4") and trace["result_inr"] == Decimal("22080.00")
    capped = rodtep(10000, "USD", "30049099", on_date, [_rule("3004")], {"USD": 92}, quantity=100)
    assert capped["result_inr"] == Decimal("1000.00")
    assert "50%" not in trace["rule"]["note"]
    assert "50%" not in capped["rule"]["note"]
