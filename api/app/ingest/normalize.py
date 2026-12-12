"""Deterministic normalizers. Return None when the input can't be parsed (never guess)."""
import math
import re
from datetime import date, datetime

from ..fields import DATE_FIELDS, NUMERIC_FIELDS

_CURRENCY = re.compile(r"(?i)\b(?:usd|inr|eur|gbp|aed)\b|\brs\b\.?|[$€£₹]")
_WEIGHT_UNITS = {"kg": 1.0, "kgs": 1.0, "kilogram": 1.0, "kilograms": 1.0, "g": 0.001,
                 "gm": 0.001, "gms": 0.001, "mt": 1000.0, "tonne": 1000.0, "tonnes": 1000.0,
                 "ton": 1000.0, "tons": 1000.0, "lb": 0.45359237, "lbs": 0.45359237}


def normalize_number(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = _CURRENCY.sub("", str(v)).strip()
    s = re.sub(r"[,\s]", "", s)  # thousands separators (Indian 1,23,456 too)
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return float(s)
    return None


_DATE_FORMATS = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y",
                 "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y", "%d-%b-%y", "%d/%m/%y"]


def normalize_date(v) -> str | None:
    """ISO yyyy-mm-dd. Slash/dash dates are read day-first (Indian documents)."""
    if v is None:
        return None
    if isinstance(v, (date, datetime)):
        return v.date().isoformat() if isinstance(v, datetime) else v.isoformat()
    s = str(v).strip()
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date().isoformat()
        except ValueError:
            continue
    return None


def normalize_weight_kg(v) -> float | None:
    """'4,850 kg' -> 4850.0; '4.85 MT' -> 4850.0. A bare number is assumed to be kg."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.fullmatch(r"\s*([\d,]+(?:\.\d+)?)\s*([a-zA-Z]*)\s*", str(v))
    if not m:
        return None
    n = normalize_number(m.group(1))
    unit = m.group(2).lower()
    if n is None:
        return None
    if unit and unit not in _WEIGHT_UNITS:
        return None
    return round(n * _WEIGHT_UNITS.get(unit, 1.0), 6)


def normalize_hs(v) -> str | None:
    """Digits only. 0 digits -> None."""
    if v is None:
        return None
    d = re.sub(r"\D", "", str(v))
    return d or None


def normalize_text(v) -> str | None:
    if v is None:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


def normalize_field(key: str, raw) -> str | None:
    """Normalized value as a string (stored in extracted_field.normalized_value)."""
    if raw is None:
        return None
    if key in NUMERIC_FIELDS:
        n = (normalize_weight_kg(raw) if key in ("net_weight_kg", "gross_weight_kg")
             else normalize_number(raw))
        return format(n, ".15g") if n is not None and math.isfinite(n) else None
    if key in DATE_FIELDS:
        return normalize_date(raw)
    if key == "hs_code":
        return normalize_hs(raw)
    if key == "currency":
        t = normalize_text(raw)
        return t.upper() if t else None
    return normalize_text(raw)
