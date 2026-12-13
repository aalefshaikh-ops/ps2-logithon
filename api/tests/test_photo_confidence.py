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
    assert f.confidence <= 0.74
    assert detail["evidence_basis"] == "unverified" and detail["evidence"] == 0.2


def test_value_in_quoted_snippet_scores_between():
    unverified, _ = scored("nothing")
    snippet, detail = scored("FOB Value USD 24,000.00")
    corroborated, _ = scored("nothing", peers={"fob_value": {"24000"}})
    assert unverified.confidence < snippet.confidence <= 0.74 < THRESHOLD <= corroborated.confidence
    assert detail["evidence_basis"] == "snippet" and detail["evidence"] == 0.6
    assert detail["weighted_score"] > 0.74  # the cap changes the score, not the recorded weighted_score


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
    first = row.confidence
    assert row.source_kind == "vision" and detail["evidence_basis"] == "snippet" and first <= THRESHOLD - 0.01
    row2, detail2 = extract("24000")
    assert detail2["evidence_basis"] == "corroborated" and row2.confidence > first


def test_confirmed_photo_field_stays_at_one():
    f = field("nothing")
    f.verified_by = "user"
    rescore([f], FakeEvidence("vision"))
    assert f.confidence == 1.0


# --- live-bug regressions: peer evidence must follow the shipment's current documents ---

def make_ship(db):
    ship = m.Shipment(ref=f"SHP-T{uuid.uuid4().hex[:6]}", client_id=db.query(m.Client.id).first()[0], cargo_type="general")
    db.add(ship)
    db.flush()
    return ship


def add_doc(db, ship, doc_type, version, kind, value, key="seller_iec", held=False, snippet=None):
    d = m.Document(shipment_id=ship.id, doc_type=doc_type, source_format="image" if kind == "vision" else "pdf",
                   channel="web", file_path="/x", sha256=uuid.uuid4().hex, version=version, status="extracted", held=held)
    db.add(d)
    db.flush()
    f = m.ExtractedField(document_id=d.id, field_key=key, raw_value=value, normalized_value=value, source_kind=kind,
                         source_snippet=snippet, confidence=0.9,
                         confidence_detail=json.dumps({"evidence": 0.6, "model": 0.95, "evidence_basis": "snippet"}))
    db.add(f)
    db.flush()
    return d, f


def refreshed(db, ship, photo_field):
    from app.documents import refresh_vision_evidence
    refresh_vision_evidence(db, ship.id)
    return photo_field.confidence, json.loads(photo_field.confidence_detail)["evidence_basis"]


def test_pdf_peer_of_another_type_corroborates_a_photo(db):
    ship = make_ship(db)
    _, photo = add_doc(db, ship, "CI", 2, "vision", "0311000151", snippet="IEC 0311000151")
    add_doc(db, ship, "SB", 1, "pdf_text", "0311000151")
    conf, basis = refreshed(db, ship, photo)
    assert basis == "corroborated" and conf >= THRESHOLD
    db.rollback()


def test_snippet_only_and_unverified_photo_fields_stay_in_review(db):
    ship = make_ship(db)
    _, snip = add_doc(db, ship, "CI", 2, "vision", "0311000151", snippet="IEC 0311000151")
    _, bare = add_doc(db, ship, "CI", 2, "vision", "0311000151", key="seller_name", snippet="nothing useful")
    assert refreshed(db, ship, snip)[0] <= 0.74 and refreshed(db, ship, snip)[1] == "snippet"
    assert refreshed(db, ship, bare)[0] <= 0.74
    db.rollback()


def test_same_type_held_and_superseded_peers_do_not_corroborate(db):
    ship = make_ship(db)
    _, photo = add_doc(db, ship, "CI", 2, "vision", "0311000151", snippet="IEC 0311000151")
    add_doc(db, ship, "CI", 1, "pdf_text", "0311000151")                 # same doc_type
    add_doc(db, ship, "SB", 1, "pdf_text", "0311000151", held=True)      # held
    add_doc(db, ship, "PO", 1, "pdf_text", "0311000151")                 # superseded by PO v2 below
    add_doc(db, ship, "PO", 2, "pdf_text", "9999999999")
    conf, basis = refreshed(db, ship, photo)
    assert basis == "snippet" and conf <= 0.74
    db.rollback()


def test_peer_arriving_after_the_photo_corroborates_it(db):
    ship = make_ship(db)
    _, photo = add_doc(db, ship, "CI", 2, "vision", "0311000151", snippet="IEC 0311000151")
    assert refreshed(db, ship, photo)[1] == "snippet"
    add_doc(db, ship, "PL", 1, "cell", "0311000151")
    assert refreshed(db, ship, photo)[1] == "corroborated"
    db.rollback()


def test_moving_a_photo_to_its_real_shipment_rescores_it(db):
    from app.services import wrong_shipment
    wrong, right = make_ship(db), make_ship(db)
    add_doc(db, right, "SB", 1, "pdf_text", "0311000151")
    doc, photo = add_doc(db, wrong, "CI", 2, "vision", "0311000151", snippet="IEC 0311000151", held=True)
    doc.hold_json = json.dumps({"codes": ["iec"], "likely_match": {"shipment_id": right.id, "ref": right.ref, "same_client": True}})
    wrong_shipment.move(db, doc, "test")
    assert json.loads(photo.confidence_detail)["evidence_basis"] == "corroborated" and photo.confidence >= THRESHOLD
    db.rollback()


def test_newly_held_text_document_does_not_corroborate_photo(db, monkeypatch):
    from app import documents
    from conftest import MockProvider, SAMPLES

    ship = make_ship(db)
    _, photo = add_doc(db, ship, "SB", 1, "vision", "24000", key="fob_value", snippet="FOB Value USD 24,000.00")
    assert refreshed(db, ship, photo)[1] == "snippet"
    mock = MockProvider()
    pdf = (SAMPLES / "SHP-0142" / "Commercial_Invoice.pdf").read_bytes()
    peer, _, _ = documents.create_document(db, ship, "invoice.pdf", pdf, "CI", provider=mock)
    hold = {"codes": ["seller_iec"], "reasons": [], "likely_match": None}
    monkeypatch.setattr(documents.wrong_shipment, "assess", lambda db, doc: hold)
    db.commit()
    documents.extract_document(db, peer, mock)

    extracted = documents.document_fields(db, peer.id)
    assert any(f.normalized_value == "24000" and f.source_kind == "pdf_text" for f in extracted)
    assert peer.held
    assert json.loads(photo.confidence_detail)["evidence_basis"] == "snippet"
    assert photo.confidence < THRESHOLD
