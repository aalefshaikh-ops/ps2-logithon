import pytest

from app.ingest.normalize import (normalize_date, normalize_field, normalize_hs, normalize_number,
                                  normalize_weight_kg)


@pytest.mark.parametrize("raw,want", [
    ("USD 24,000.00", 24000.0), ("$1,234.50", 1234.5), ("₹ 1,23,456", 123456.0), (12, 12.0),
    ("Rs. 500", 500.0), ("n/a", None), (None, None), ("1.2.3", None)])
def test_number(raw, want):
    assert normalize_number(raw) == want


@pytest.mark.parametrize("raw,want", [
    ("05/12/2026", "2026-12-05"), ("05-Dec-2026", "2026-12-05"), ("05 Dec 2026", "2026-12-05"),
    ("2026-12-05", "2026-12-05"), ("Dec 5, 2026", "2026-12-05"), ("garbage", None), (None, None)])
def test_date(raw, want):
    assert normalize_date(raw) == want


@pytest.mark.parametrize("raw,want", [
    ("43,000.00 KGS", 43000.0), ("4.85 MT", 4850.0), ("500 g", 0.5), ("100 lbs", 45.359237),
    ("43000", 43000.0), ("12 parsecs", None), (None, None)])
def test_weight(raw, want):
    assert normalize_weight_kg(raw) == want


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
