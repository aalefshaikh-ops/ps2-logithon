"""Pure validation over normalized document snapshots."""
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha1
from itertools import combinations

from rapidfuzz.fuzz import token_set_ratio

from ..fields import FIELD_KEYS, NUMERIC_FIELDS, REQUIRED_FIELDS

DOC_ORDER = ("PO", "CI", "PL", "SI", "SB")
MONEY = {"unit_price", "total_value", "fob_value"}
WEIGHTS = {"net_weight_kg", "gross_weight_kg"}
HIGH = MONEY | {"quantity", "hs_code", "currency"}
MEDIUM = WEIGHTS | {"package_count", "incoterm"}
FUZZY = {"buyer_name", "buyer_address", "seller_name", "consignee",
         "port_of_loading", "port_of_discharge"}
TOLERANCES = dict.fromkeys(MONEY, Decimal("0.005")) | dict.fromkeys(WEIGHTS, Decimal("0.01"))


@dataclass(frozen=True)
class FieldSnapshot:
    value: str | None
    source_snippet: str | None = None
    verified: bool = False


@dataclass(frozen=True)
class DocumentSnapshot:
    id: int
    doc_type: str
    version: int
    fields: dict[str, FieldSnapshot]
    ready: bool = True


@dataclass(frozen=True)
class ShipmentSnapshot:
    documents: list[DocumentSnapshot]
    cargo_type: str
    cargo_requirements: dict[str, dict[str, bool]]


@dataclass(frozen=True)
class EvidenceValue:
    document_id: int
    doc_type: str
    value: str | None
    source_snippet: str | None


@dataclass(frozen=True)
class IssueDraft:
    kind: str
    field_key: str | None
    severity: str
    values: tuple[EvidenceValue, ...] = ()
    required_doc_type: str | None = None
    majority_value: str | None = None
    note: str | None = None

    @property
    def issue_key(self) -> str:
        types = "" if self.kind == "mismatch" else ",".join(sorted({v.doc_type for v in self.values}))
        return sha1("|".join((self.kind, self.field_key or "", types,
                              self.required_doc_type or "")).encode()).hexdigest()


def document_order(doc_type: str) -> tuple[int, str]:
    return (DOC_ORDER.index(doc_type) if doc_type in DOC_ORDER else len(DOC_ORDER), doc_type)


def latest_documents(documents: list[DocumentSnapshot]) -> list[DocumentSnapshot]:
    latest = {}
    for doc in sorted(documents, key=lambda d: (d.version, d.id)):
        if doc.doc_type != "OTHER":
            latest[doc.doc_type] = doc
    return sorted(latest.values(), key=lambda d: document_order(d.doc_type))


def _text(value: str) -> str:
    return " ".join(value.casefold().split())


def _tokens(value: str) -> str:
    return re.sub(r"[^\w]+", " ", value.replace(".", "")).strip()


def _matches(key: str, left: str, right: str) -> bool:
    a, b = _text(left), _text(right)
    if a == b:
        return True
    if key in NUMERIC_FIELDS:
        try:
            x, y = Decimal(a), Decimal(b)
        except InvalidOperation:
            return False
        if not x.is_finite() or not y.is_finite():
            return False
        return abs(x - y) <= max(abs(x), abs(y)) * TOLERANCES.get(key, Decimal(0))
    if key in FUZZY:
        return token_set_ratio(_tokens(a), _tokens(b)) >= 90
    return False


def _severity(key: str) -> str:
    if key in HIGH:
        return "high"
    return "medium" if key in MEDIUM else "low"


def _majority(key: str, values: tuple[EvidenceValue, ...]) -> str | None:
    scores = [(sum(_matches(key, v.value, other.value) for other in values), v.value) for v in values]
    best = max(count for count, _ in scores)
    winners = [value for count, value in scores if count == best]
    if best > len(values) / 2 and all(_matches(key, a, b) for a, b in combinations(winners, 2)):
        return winners[0]
    return None


def observed_field(doc: DocumentSnapshot, key: str) -> FieldSnapshot | None:
    field = doc.fields.get(key)
    if not field or not field.value or not field.value.strip():
        return None
    if field.verified:
        return field
    snippet = _text(field.source_snippet or "")
    if key == "quantity" and re.match(r"^(?:total )?(?:packages?|package count)\b", snippet):
        return None
    if (key == "unit" and not re.match(r"^(?:unit|uom)\b", snippet)
            and re.search(r"\bper\s+" + re.escape(_text(field.value)) + r"\b", snippet)):
        return None
    return field


def validate(snapshot: ShipmentSnapshot) -> list[IssueDraft]:
    docs = latest_documents(snapshot.documents)
    present = {doc.doc_type for doc in docs}
    requirements = snapshot.cargo_requirements.get(snapshot.cargo_type, {})
    drafts = [IssueDraft("missing_document", None, "high" if regulatory else "medium",
                         required_doc_type=doc_type)
              for doc_type, regulatory in sorted(requirements.items()) if doc_type not in present]
    evidence = {key: [] for key in FIELD_KEYS}
    for doc in docs:
        if not doc.ready:
            continue
        for key in FIELD_KEYS:
            field = observed_field(doc, key)
            value = field.value.strip() if field else None
            observed = EvidenceValue(doc.id, doc.doc_type, value, field.source_snippet if field else None)
            if value:
                evidence[key].append(observed)
            elif key in REQUIRED_FIELDS.get(doc.doc_type, ()):
                drafts.append(IssueDraft("missing_field", key, _severity(key), (observed,)))

    mixed_currency = len({_text(v.value) for v in evidence["currency"]}) > 1
    for key, entries in evidence.items():
        values = tuple(entries)
        if key in MONEY and mixed_currency:
            continue
        if all(_matches(key, a.value, b.value) for a, b in combinations(values, 2)):
            continue
        severity, note = _severity(key), None
        if key == "hs_code" and all(re.fullmatch(r"[0-9]{8}", v.value) for v in values):
            if len({v.value[:6] for v in values}) == 1:
                severity, note = "medium", "same heading, different tariff line"
        drafts.append(IssueDraft("mismatch", key, severity, values,
                                 majority_value=_majority(key, values), note=note))
    return drafts
