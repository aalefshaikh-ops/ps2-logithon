import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError

from app import documents
from app import models as m
from app.llm import service as llm
from app.llm.base import DocInput

from conftest import MockProvider


@pytest.fixture
def ship(db_session):
    return db_session.scalar(select(m.Shipment).where(m.Shipment.ref == "SHP-0142"))


def test_sha256_dedupe_and_versioning(db_session, ship, samples, mock):
    ci = (samples / "Commercial_Invoice.pdf").read_bytes()
    d1, dup1, _ = documents.create_document(db_session, ship, "ci.pdf", ci, "CI", provider=mock)
    d2, dup2, _ = documents.create_document(db_session, ship, "again.pdf", ci, "CI", provider=mock)
    assert not dup1 and dup2 and d2.id == d1.id and d1.version == 1
    d3, dup3, _ = documents.create_document(db_session, ship, "ci_v2.pdf", ci + b"\n%v2", "CI",
                                            provider=mock)
    assert not dup3 and d3.version == 2 and d3.supersedes_id == d1.id
    assert mock.calls == []  # explicit doc_type: classifier not called
    db_session.commit()


def test_classifier_used_when_doc_type_absent(db_session, ship, samples, mock):
    data = (samples / "PO.pdf").read_bytes()
    doc, _, _ = documents.create_document(db_session, ship, "po.pdf", data, provider=mock)
    assert doc.doc_type == "CI" and mock.calls == ["classify"]  # mock always answers CI


def test_eml_attachment_becomes_own_document_deduped(db_session, ship, samples, mock):
    pl = (samples / "Packing_List.xlsx").read_bytes()
    pl_doc, _, _ = documents.create_document(db_session, ship, "Packing_List.xlsx", pl, "PL",
                                             provider=mock)
    eml = (samples / "Shipping_Instructions.eml").read_bytes()
    si, _, kids = documents.create_document(db_session, ship, "si.eml", eml, "SI", provider=mock)
    assert si.source_format == "email" and len(kids) == 1
    assert kids[0].id == pl_doc.id  # byte-identical attachment collapses onto the uploaded PL


def test_unsupported_and_unknown_type(db_session, ship, mock):
    with pytest.raises(ValueError):
        documents.create_document(db_session, ship, "x.docx", b"x", provider=mock)
    with pytest.raises(ValueError):
        documents.create_document(db_session, ship, "x.csv", b"a,b", "NOPE", provider=mock)


def test_cache_hit_skips_provider(tmp_path, mock):
    doc = DocInput(text="FOB Value USD 24,000.00")
    f1, hit1 = llm.extract_fields(doc, "sha-a", mock, tmp_path)
    f2, hit2 = llm.extract_fields(doc, "sha-a", mock, tmp_path)
    assert (hit1, hit2) == (False, True) and mock.calls == ["extract"] and f1 == f2
    assert f1["fob_value"]["confidence"] == 0.95 and f1["hs_code"]["value"] is None


def test_cache_key_separates_tasks(tmp_path, mock):
    doc = DocInput(text="x")
    llm.classify(doc, "sha-b", mock, tmp_path)
    _, hit = llm.extract_fields(doc, "sha-b", mock, tmp_path)
    assert not hit  # classify result must not satisfy extract


def test_invalid_output_retries_once_then_low_confidence_and_not_cached(tmp_path):
    bad = MockProvider(extract_out=lambda: "not an object")
    fields, hit = llm.extract_fields(DocInput(text="x"), "sha-c", bad, tmp_path)
    assert bad.calls == ["extract", "extract"] and not hit
    assert all(v["confidence"] == 0.2 and v["value"] is None for v in fields.values())
    assert not list(tmp_path.glob("*.json"))


def test_retry_recovers(tmp_path):
    outs = iter(["junk", {"fob_value": {"value": 1, "confidence": 0.9, "page": 1, "source_snippet": "s"}}])
    p = MockProvider(extract_out=lambda: next(outs))
    fields, _ = llm.extract_fields(DocInput(text="x"), "sha-d", p, tmp_path)
    assert p.calls == ["extract", "extract"] and fields["fob_value"]["value"] == 1


def test_audit_event_is_insert_only(db_session):
    from app import audit
    audit.log(db_session, "t", "test", "x", 1)
    db_session.commit()
    ev = db_session.scalar(select(m.AuditEvent).order_by(m.AuditEvent.id.desc()))
    with pytest.raises(DatabaseError):
        db_session.execute(text("UPDATE audit_event SET actor='evil' WHERE id=:i"), {"i": ev.id})
    db_session.rollback()
    with pytest.raises(DatabaseError):
        db_session.execute(text("DELETE FROM audit_event"))
    db_session.rollback()
    # every write above produced an audit row
    assert db_session.scalar(select(m.AuditEvent).where(m.AuditEvent.action == "document.upload"))
