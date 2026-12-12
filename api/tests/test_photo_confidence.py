"""Photo/scan fields must not clear the review threshold on the model's say-so alone."""
import json
import uuid
from types import SimpleNamespace

import pytest

from app import models as m
from app.config import settings
from app.db import SessionLocal
from app.documents import peer_values, rescore
from app.engine.confidence import THRESHOLD, score_field


class FakeEvidence:
    def __init__(self, kind, measured=0.5):
        self.kind, self.measured = kind, measured

    def locate(self, key, value, page, snippet, number_format=None):
        return self.measured, self.kind, 1, None, snippet


def field(snippet, key="fob_value", value="24000", model=0.95):
    return SimpleNamespace(field_key=key, normalized_value=value, raw_value=value, confidence=model,
                           confidence_detail=None, page=1, source_snippet=snippet, bbox_json=None,
                           source_kind=None, verified_by=None)


def scored(snippet, peers=None, kind="vision"):
    f = field(snippet)
    rescore([f], FakeEvidence(kind), peers=peers)
    return f, json.loads(f.confidence_detail)


def test_unverified_photo_read_goes_to_review():
    f, detail = scored("no number to be seen here")
    assert f.confidence < THRESHOLD
    assert detail["evidence_basis"] == "unverified" and detail["evidence"] == 0.2


def test_value_in_quoted_snippet_scores_between():
    unverified, _ = scored("nothing")
    snippet, detail = scored("FOB Value USD 24,000.00")
    corroborated, _ = scored("nothing", peers={"fob_value": {"24000"}})
    assert unverified.confidence < snippet.confidence < corroborated.confidence
    assert detail["evidence_basis"] == "snippet" and detail["evidence"] == 0.6


def test_corroborated_by_a_text_source_scores_high():
    f, detail = scored("nothing", peers={"fob_value": {"24000"}})
    assert f.confidence >= THRESHOLD
    assert detail["evidence_basis"] == "corroborated" and detail["evidence"] == 0.9


def test_other_peer_value_does_not_corroborate():
    _, detail = scored("nothing", peers={"fob_value": {"21600"}})
    assert detail["evidence_basis"] == "unverified"


def test_empty_value_has_no_evidence():
    f = field("x", value=None)
    rescore([f], FakeEvidence("vision"))
    assert json.loads(f.confidence_detail)["evidence"] == 0.0


def test_text_sources_are_unchanged():
    f, detail = scored("FOB Value USD 24,000.00", peers={"fob_value": {"24000"}}, kind="pdf_text")
    expected, expected_detail = score_field("fob_value", {"fob_value": "24000"}, 0.5, 0.95)
    assert f.confidence == expected and "evidence_basis" not in detail
    assert detail == expected_detail


@pytest.fixture
def db(db_session):
    with SessionLocal() as s:
        yield s


def test_peer_values_use_current_text_sourced_documents_only(db):
    ship = m.Shipment(ref=f"SHP-T{uuid.uuid4().hex[:6]}", client_id=db.query(m.Client.id).first()[0], cargo_type="general")
    db.add(ship)
    db.flush()

    def doc(doc_type, version, kind, value, held=False):
        d = m.Document(shipment_id=ship.id, doc_type=doc_type, source_format="pdf", channel="web",
                       file_path="/x", sha256=uuid.uuid4().hex, version=version, status="extracted", held=held)
        db.add(d)
        db.flush()
        db.add(m.ExtractedField(document_id=d.id, field_key="fob_value", normalized_value=value,
                                source_kind=kind, confidence=1))
        db.flush()
        return d
    scan = doc("CI", 2, "vision", "24000")
    doc("PO", 1, "pdf_text", "24000")
    doc("PL", 1, "cell", "21600")
    doc("SI", 1, "vision", "99999")            # vision peers never corroborate
    doc("SB", 1, "pdf_text", "11111", held=True)  # held (wrong shipment) never corroborates
    doc("CI", 1, "pdf_text", "55555")          # the scan's own earlier version never corroborates it
    assert peer_values(db, scan) == {"fob_value": {"24000", "21600"}}
    db.rollback()


def test_scan_extraction_end_to_end(db):
    from app import documents
    from conftest import MockProvider, SAMPLES
    ship = m.Shipment(ref=f"SHP-T{uuid.uuid4().hex[:6]}", client_id=db.query(m.Client.id).first()[0], cargo_type="general")
    db.add(ship)
    db.flush()
    png = (SAMPLES / "eval" / "EVAL-01-invoice-scan.png").read_bytes()
    mock = MockProvider()  # quotes "FOB Value USD 24,000.00" with model confidence 0.95

    def extract(peer_value):
        if peer_value:
            pl = m.Document(shipment_id=ship.id, doc_type="PL", source_format="xlsx", channel="web", file_path="/x",
                            sha256=uuid.uuid4().hex, status="extracted")
            db.add(pl)
            db.flush()
            db.add(m.ExtractedField(document_id=pl.id, field_key="fob_value", normalized_value=peer_value,
                                    source_kind="cell", confidence=1))
            db.flush()
        doc, _, _ = documents.create_document(db, ship, f"{uuid.uuid4().hex}.png", png + uuid.uuid4().bytes, "CI", provider=mock)
        db.commit()  # extract_document takes its own write lock, so no transaction may be open
        documents.extract_document(db, doc, mock)
        row = next(f for f in documents.document_fields(db, doc.id) if f.field_key == "fob_value")
        return row, json.loads(row.confidence_detail)

    row, detail = extract(None)
    assert row.source_kind == "vision" and detail["evidence_basis"] == "snippet"
    row2, detail2 = extract("24000")
    assert detail2["evidence_basis"] == "corroborated" and row2.confidence > row.confidence
