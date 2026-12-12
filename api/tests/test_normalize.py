from decimal import Decimal

import pytest

from app.engine.confidence import score_field
from app.ingest.evidence import match
from app.ingest.normalize import (normalize_date, normalize_field, normalize_hs, normalize_weight_kg,
                                  number_hint, parse_number)


@pytest.mark.parametrize(("raw", "expected"), [
    ("1.234,50", "1234.50"), ("1,234.50", "1234.50"), ("1.234", None), ("1,234", None),
    ("12,50", "12.50"), ("12.50", "12.50"), ("1.234.567,89", "1234567.89"),
    ("EUR 2.400,00", "2400.00"), ("AED 1\u00a0234,50", "1234.50"), ("€ (1.234,50)", "-1234.50"),
    ("USD 24,000.00", "24000.00"), ("₹ 1,23,456", "123456"), ("Rs. 500", "500"),
    ("$ 24,000", None), ("12", "12"), ("n/a", None), ("1.2.3", None),
])
def test_number(raw, expected):
    assert parse_number(raw) == (Decimal(expected) if expected is not None else None)


def test_document_hint_only_resolves_supported_grouping():
    # Currency symbols alone do not choose a locale. Independent grouping and
    # no decimal evidence allow the single three-digit group in "$ 24,000".
    grouping = number_hint(["12,345,678", "17"])
    assert grouping == "group:,"
    assert parse_number("$ 24,000", grouping) == 24000
    assert parse_number("$ 24,00", grouping) == 24
    assert parse_number("1.234", number_hint(["12,50", "2.345,67"])) == 1234
    mixed = number_hint(["1.234,50", "1,234.50"])
    assert mixed is None
    assert parse_number("1.234", mixed) is None
    assert match("fob_value", "1234.5", "Value EUR 1.234,50")[0] == 1


def test_ambiguous_numeric_value_caps_confidence():
    normalized = normalize_field("fob_value", "1,234")
    assert normalized is None
    confidence, detail = score_field("fob_value", {"fob_value": normalized}, 1, 1, numeric_parse_failed=True)
    assert confidence == 0.5 and detail["numeric_parse_failed"]


@pytest.mark.parametrize("raw,want", [
    ("05/12/2026", "2026-12-05"), ("05-Dec-2026", "2026-12-05"), ("05 Dec 2026", "2026-12-05"),
    ("2026-12-05", "2026-12-05"), ("Dec 5, 2026", "2026-12-05"), ("garbage", None), (None, None)])
def test_date(raw, want):
    assert normalize_date(raw) == want


@pytest.mark.parametrize("raw,want", [
    ("43,000.00 KGS", 43000.0), ("4.85 MT", 4850.0), ("500 g", 0.5), ("100 lbs", 45.359237), ("1,25 MT", 1250), ("1.234,50 kg", 1234.5),
    ("43000", 43000.0), ("12 parsecs", None), (None, None)])
def test_weight(raw, want):
    assert normalize_weight_kg(raw) == (Decimal(str(want)) if want is not None else None)


@pytest.mark.parametrize("raw,want", [("2007.99.10", "20079910"), ("HS 2007 9910", "20079910"),
                                      ("n/a", None), (None, None)])
def test_hs(raw, want):
    assert normalize_hs(raw) == want


def test_normalize_field_dispatch():
    assert normalize_field("fob_value", "USD 24,000.00") == "24000"
    assert normalize_field("gross_weight_kg", "43,000.00 KGS") == "43000"
    assert normalize_field("invoice_date", "05/12/2026") == "2026-12-05"
    assert normalize_field("hs_code", "2007.99.10") == "20079910"
    assert normalize_field("currency", " usd ") == "USD"
    assert normalize_field("buyer_name", "  Al   Noor \n LLC ") == "Al Noor LLC"
    assert normalize_field("fob_value", None) is None


@pytest.mark.parametrize(("key", "label"), [
    ("po_no", "PO no"), ("hs_code", "HS code"), ("seller_iec", "Seller IEC"),
    ("fob_value", "FOB value"), ("ci_pl_si_sb_inr_usd", "CI PL SI SB INR USD"),
    ("gross_weight_kg", "Gross weight (kg)"),
])
def test_field_labels_keep_export_acronyms(key, label):
    from app.fields import field_label

    assert field_label(key) == label
