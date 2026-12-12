"""Deterministic normalizers. Return None when the input can't be parsed (never guess)."""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from ..fields import DATE_FIELDS, NUMERIC_FIELDS

_WEIGHT_UNITS = {unit: Decimal(factor) for factor, units in {
    "1": "kg kgs kilogram kilograms", "0.001": "g gm gms",
    "1000": "mt tonne tonnes ton tons", "0.45359237": "lb lbs",
}.items() for unit in units.split()}
_CURRENCY = re.compile(r"(?i)(?<![a-z])(?:usd|inr|eur|gbp|aed|rs\.?)(?![a-z])|[$€£₹]")
NUMBER_TOKEN = re.compile(r"(?<![\w.,])[-+]?\d+(?:[.,\u00a0\u202f]\d+)*(?!\w|[.,]\d)")


def _parts(raw: str):
    value = re.sub(r"\s+", "", _CURRENCY.sub("", raw.strip()))
    sign = "-" if value.startswith("(") and value.endswith(")") else ""
    if sign:
        value = value[1:-1]
    elif value.startswith(("-", "+")):
        sign, value = value[0], value[1:]
    return sign, value


def _groups(value, sep):
    parts = value.split(sep)
    if len(parts) == 1:
        return value.isascii() and value.isdigit()
    if not re.fullmatch(r"[1-9][0-9]{0,2}", parts[0]):
        return False
    international = all(re.fullmatch(r"[0-9]{3}", group) for group in parts[1:])
    indian = (sep == "," and len(parts) > 2 and len(parts[0]) <= 2
              and bool(re.fullmatch(r"[0-9]{3}", parts[-1]))
              and all(re.fullmatch(r"[0-9]{2}", group) for group in parts[1:-1]))
    return international or indian


def _decimal_separator(value):
    if "," in value and "." in value:
        return "," if value.rindex(",") > value.rindex(".") else "."
    for sep in ",.":
        if value.count(sep) == 1:
            left, right = value.split(sep)
            if 1 <= len(right) <= 2 or left == "0":
                return sep
    return None


def parse_number(raw: str, hint: str | None = None) -> Decimal | None:
    """Parse a numeric token. A dot/comma hint is the observed document decimal separator."""
    sign, value = _parts(raw)
    if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)*", value):
        return None
    decimal_sep = _decimal_separator(value)
    if decimal_sep:
        integer, fractional = value.rsplit(decimal_sep, 1)
        group_sep = "," if decimal_sep == "." else "."
        if not _groups(integer, group_sep):
            return None
        return Decimal(sign + integer.replace(group_sep, "") + "." + fractional)
    sep = "," if "," in value else "." if "." in value else None
    if sep is None:
        return Decimal(sign + value)
    if not _groups(value, sep):
        return None
    # A lone three-digit group (even "$ 24,000") needs independent grouping evidence.
    # A different observed decimal separator, or a grouping-only document, supplies it.
    other = "," if sep == "." else "."
    if value.count(sep) == 1 and hint not in (other, f"group:{sep}"):
        return None
    return Decimal(sign + value.replace(sep, ""))


def number_hint(tokens) -> str | None:
    decimals, groupings = set(), set()
    for token in tokens:
        if parse_number(token) is None:
            continue
        _, value = _parts(token)
        if sep := _decimal_separator(value):
            decimals.add(sep)
        elif rep := next((sep for sep in ",." if value.count(sep) >= 2), None):
            groupings.add(rep)
    if len(decimals) == 1:
        return decimals.pop()
    if not decimals and len(groupings) == 1:
        return "group:" + groupings.pop()
    return None


def _numeric(raw, hint=None):
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float, Decimal)):
        try:
            number = Decimal(str(raw))
            return number if number.is_finite() else None
        except InvalidOperation:
            return None
    return parse_number(str(raw), hint)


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


def normalize_weight_kg(raw, hint: str | None = None) -> Decimal | None:
    """Convert an optional weight unit to kg. Bare numbers already represent kg."""
    if not isinstance(raw, str):
        return _numeric(raw, hint)
    unit = re.search(r"([a-z]+)\s*$", raw, re.I)
    if unit and unit[1].lower() in _WEIGHT_UNITS:
        number = parse_number(raw[:unit.start()], hint)
        return number * _WEIGHT_UNITS[unit[1].lower()] if number is not None else None
    return parse_number(raw, hint)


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


def normalize_field(key: str, raw, hint: str | None = None) -> str | None:
    """Normalized value as a string (stored in extracted_field.normalized_value)."""
    if raw is None:
        return None
    if key in NUMERIC_FIELDS:
        n = (normalize_weight_kg(raw, hint) if key in ("net_weight_kg", "gross_weight_kg")
             else _numeric(raw, hint))
        if n is None:
            return None
        value = format(n, "f")
        return value.rstrip("0").rstrip(".") if "." in value else value
    if key in DATE_FIELDS:
        return normalize_date(raw)
    if key == "hs_code":
        return normalize_hs(raw)
    if key == "currency":
        t = normalize_text(raw)
        return t.upper() if t else None
    return normalize_text(raw)
