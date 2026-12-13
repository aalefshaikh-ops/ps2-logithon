"""Deterministic field checks. Inputs are normalized strings and measured source evidence."""
import re
from decimal import Decimal

from pycountry import currencies

from ..fields import DATE_FIELDS, NUMERIC_FIELDS
from ..ingest.normalize import normalize_date

THRESHOLD = 0.75
UNCORROBORATED = frozenset({"snippet", "unverified"})  # vision evidence bases that never clear review alone
INCOTERMS = frozenset("EXW FCA CPT CIP DAP DPU DDP FAS FOB CFR CIF".split())
MONEY_CHECK = {"quantity", "unit_price", "total_value"}
WEIGHT_CHECK = {"net_weight_kg", "gross_weight_kg"}


def valid_format(key: str, value: str | None) -> bool:
    if not value:
        return False
    if key in NUMERIC_FIELDS:
        return bool(re.fullmatch(r"-?\d+(?:\.\d+)?(?:e[+-]?\d+)?", value)) and Decimal(value) > 0
    if key == "hs_code":
        return bool(re.fullmatch(r"[0-9]{8}", value))
    if key == "seller_iec":
        return bool(re.fullmatch(r"[A-Za-z0-9]{10}", value))
    if key == "currency":
        return currencies.get(alpha_3=value) is not None
    if key == "incoterm":
        return value.upper() in INCOTERMS
    if key in DATE_FIELDS:
        return normalize_date(value) == value
    return True


def _consistent(key: str, values: dict[str, str | None]) -> bool:
    if key in MONEY_CHECK and all(valid_format(k, values.get(k)) for k in MONEY_CHECK):
        expected = Decimal(values["quantity"]) * Decimal(values["unit_price"])
        return abs(Decimal(values["total_value"]) - expected) <= expected * Decimal("0.005")
    if key in WEIGHT_CHECK and all(valid_format(k, values.get(k)) for k in WEIGHT_CHECK):
        return Decimal(values["net_weight_kg"]) <= Decimal(values["gross_weight_kg"])
    return True


def score_field(key: str, values: dict[str, str | None], evidence: float, model: float,
                confirmed: bool = False, *, numeric_parse_failed: bool = False,
                evidence_basis: str | None = None) -> tuple[float, dict]:
    format_score = float(valid_format(key, values.get(key)))
    consistency = float(_consistent(key, values))
    weighted = round(0.40 * evidence + 0.25 * format_score + 0.20 * consistency + 0.15 * model, 4)
    detail = {"evidence": evidence, "format": format_score, "consistency": consistency,
              "model": model, "weighted_score": weighted}
    if numeric_parse_failed:
        detail["numeric_parse_failed"] = True
        return min(weighted, 0.5), detail
    if confirmed:
        return 1.0, detail
    if evidence_basis in UNCORROBORATED:
        # A photo read with no second source stays in review; weighted_score above is left uncapped.
        return min(weighted, THRESHOLD - 0.01), detail
    # A fully evidenced arithmetic error can otherwise exceed the confirmation threshold.
    return (weighted if format_score and consistency else min(weighted, 0.74)), detail
