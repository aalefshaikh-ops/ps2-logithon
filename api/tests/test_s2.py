import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.config import settings
from app.db import SessionLocal
from app.engine.confidence import THRESHOLD, score_field
from app.ingest.evidence import Evidence, match
from app.llm import service as llm
from app.main import app

from conftest import MockProvider


@pytest.mark.parametrize(("key", "values", "evidence", "component"), [
    ("hs_code", {"hs_code": "123456"}, 1.0, "format"),
    ("net_weight_kg", {"net_weight_kg": "11", "gross_weight_kg": "10"}, 1.0, "consistency"),
    ("total_value", {"quantity": "2", "unit_price": "10", "total_value": "25"}, 1.0, "consistency"),
    ("currency", {"currency": "ZZZ"}, 1.0, "format"),
    ("fob_value", {"fob_value": "24500"}, 0.0, "evidence"),
])
def test_bad_values_need_confirmation(key, values, evidence, component):
    score, detail = score_field(key, values, evidence, 1.0)
    assert score < THRESHOLD
    assert detail[component] == 0
    assert score_field(key, values, evidence, 1.0, confirmed=True)[0] == 1


def test_clean_evidence_and_score():
    assert match("fob_value", "24000", "FOB USD 24,000.00")[0] == 1
    assert match("fob_value", "2400", "FOB USD 24,000.00")[0] == 0
    assert match("buyer_name", "Al Noor Foodstuff Trading", "Al N00r Foodstuff Trading")[0] == 0.7
    assert match("net_weight_kg", "4850", "Net weight: 4.85 MT")[0] == 1
    score, detail = score_field("total_value",
                                {"quantity": "2", "unit_price": "10", "total_value": "20.10"}, 1, 0.9)
    assert score == 0.985
    assert detail["consistency"] == 1


def test_pdf_bbox_targets_fob_row(samples):
    data = (samples / "Commercial_Invoice.pdf").read_bytes()
    source = Evidence(data, "pdf", None)
    score, kind, page, bbox, _ = source.locate("fob_value", "24000", 1, "FOB Value USD 24,000.00")
    assert (score, kind, page) == (1, "pdf_text", 1)
    assert 0 < bbox["x0"] < bbox["x1"] < bbox["page_w"]
    assert 0 < bbox["top"] < bbox["bottom"] < bbox["page_h"]
    words = source.pages[0][3]
    assert any(w["text"] == "FOB" and abs(w["top"] - bbox["top"]) < 1 for w in words)


def test_excel_cell_evidence(samples):
    data = (samples / "Packing_List.xlsx").read_bytes()
    source = Evidence(data, "xlsx", None)
    score, kind, _, bbox, snippet = source.locate("quantity", "46800", None, "A9=Total Quantity | B9=46800")
    assert score == 1 and kind == "cell" and bbox is None and snippet.endswith("!B9")


@pytest.fixture
def client(db_session, monkeypatch, mock, request):
    monkeypatch.setattr(settings, "auto_extract", False)
    monkeypatch.setattr(llm, "_provider", mock)
    with TestClient(app) as client:
        response = client.post("/shipments", json={"ref": request.node.name, "client_id": 1})
        assert response.status_code == 201
        assert response.json()["status"] == "awaiting_documents"
        yield client, response.json()["id"]


def upload(client, sid, name, data, doc_type=None):
    response = client.post(f"/shipments/{sid}/documents", files={"file": (name, data)},
                           data={"doc_type": doc_type} if doc_type else {})
    return response.raise_for_status().json()["document"]


def test_background_transitions_and_confirm_audit(client, monkeypatch, samples, tmp_path):
    client, sid = client
    started, release = Event(), Event()

    def blocked():
        started.set()
        assert release.wait(timeout=5)
        return {"fob_value": {"value": "24500", "confidence": 1, "page": 1}}

    mock = MockProvider(blocked)
    monkeypatch.setattr(llm, "_provider", mock)
    monkeypatch.setattr(settings, "cache_dir", tmp_path)
    doc = upload(client, sid, "ci.pdf", (samples / "Commercial_Invoice.pdf").read_bytes(), "CI")
    did = doc["id"]
    assert doc["status"] == "uploaded"
    with ThreadPoolExecutor() as pool:
        result = pool.submit(client.post, f"/documents/{did}/extract")
        try:
            assert started.wait(timeout=5)
            running = client.get(f"/documents/{did}").json()
            assert running["status"] == "extracting" and running["progress"]
            assert client.post(f"/documents/{did}/extract").json()["queued"] is False
        finally:
            release.set()
        assert result.result(timeout=5).status_code == 202
    assert mock.calls == ["extract"]
    assert client.get(f"/documents/{did}").json()["status"] == "extracted"
    assert client.get(f"/documents/{did}/pages").json()[0]["width"] > 0
    field = next(f for f in client.get(f"/documents/{did}/fields").json() if f["field_key"] == "fob_value")
    assert field["needs_confirmation"] and field["bbox_json"] is None
    edited = client.patch(f"/extracted-fields/{field['id']}", json={"value": "24000", "confirm": True})
    edited = edited.raise_for_status().json()
    assert edited["confidence"] == 1 and edited["verified_at"] and edited["bbox_json"]
    assert edited["confidence_detail"]["model"] == 1
    with SessionLocal() as db:
        ev = db.scalar(select(m.AuditEvent).where(m.AuditEvent.action == "field.confirm",
                                                 m.AuditEvent.entity_id == field["id"]))
        assert json.loads(ev.before_json)["normalized"] == "24500"
        assert json.loads(ev.after_json)["normalized"] == "24000"


def test_batch_record_precedence_and_override(client, monkeypatch, tmp_path):
    client, sid = client
    values = iter(["25000", "24000", "24000"])
    mock = MockProvider(lambda: {"fob_value": {"value": next(values), "confidence": 1}})
    monkeypatch.setattr(llm, "_provider", mock)
    monkeypatch.setattr(settings, "cache_dir", tmp_path)
    sb = upload(client, sid, "sb.csv", b"FOB,25000", "SB")
    ci = upload(client, sid, "ci.csv", b"FOB,24000", "CI")
    response = client.post(f"/shipments/{sid}/extract-all")
    assert response.status_code == 202
    assert response.json()["queued_document_ids"] == [sb["id"], ci["id"]]
    row, = client.get(f"/shipments/{sid}/record").json()
    assert row["source_document_id"] == ci["id"] and row["value"] == "24000"
    assert row["status"] == "unverified"
    field = next(f for f in client.get(f"/documents/{ci['id']}/fields").json() if f["field_key"] == "fob_value")
    assert client.patch(f"/extracted-fields/{field['id']}", json={"confirm": True}).status_code == 200
    assert client.get(f"/shipments/{sid}/record").json()[0]["status"] == "verified"
    response = client.patch(f"/documents/{ci['id']}", json={"doc_type": "PO"})
    assert response.json()["status"] == "extracting"
    assert client.get(f"/documents/{ci['id']}").json()["doc_type"] == "PO"
    assert mock.calls == ["extract"] * 3  # changed type bypasses the original extraction cache


def test_auto_extract_and_failed_audit(client, monkeypatch, tmp_path):
    client, sid = client
    monkeypatch.setattr(settings, "auto_extract", True)
    monkeypatch.setattr(settings, "cache_dir", tmp_path)

    def fail():
        raise RuntimeError("provider offline")

    mock = MockProvider(fail)
    monkeypatch.setattr(llm, "_provider", mock)
    doc = upload(client, sid, "automatic.csv", b"FOB,24000")
    assert doc["status"] == "extracting"
    did = doc["id"]
    assert mock.calls == ["classify", "extract"]
    failed = client.get(f"/documents/{did}").json()
    assert failed["status"] == "failed" and failed["error"] == "provider offline"
    with SessionLocal() as db:
        assert db.scalar(select(m.AuditEvent).where(m.AuditEvent.action == "extract_failed",
                                                     m.AuditEvent.entity_id == did))


def test_other_extraction_stays_out_of_checks(client, monkeypatch, tmp_path):
    http, sid = client
    monkeypatch.setattr(settings, "cache_dir", tmp_path)
    first = upload(http, sid, "invoice.csv", b"FOB,24000", "CI")
    other = upload(http, sid, "unrelated.csv", b"FOB,99999", "OTHER")
    http.post(f"/documents/{first['id']}/extract").raise_for_status()
    monkeypatch.setattr(llm.get_provider(), "extract_out", {"fob_value": {"value": "99999", "confidence": 1}})
    http.post(f"/documents/{other['id']}/extract").raise_for_status()
    loaded = http.get(f"/documents/{other['id']}").json()
    assert loaded["progress"] == "Not recognised as an export document; not used in checks"
    matrix = http.get(f"/shipments/{sid}/compare").json()
    assert [column["doc_type"] for column in matrix["columns"]] == ["CI"]
    assert not any(issue["kind"] == "mismatch" for issue in http.get(f"/shipments/{sid}/issues").json())
    assert next(row for row in http.get(f"/shipments/{sid}/record").json()
                if row["field_key"] == "fob_value")["value"] == "24000"


@pytest.mark.parametrize("error", [httpx.ConnectError("Connection refused"), httpx.ReadTimeout("Timed out")])
def test_offline_extraction_shows_retry_message_and_audits_raw_error(client, monkeypatch, tmp_path, error):
    from app.llm.ollama import OllamaProvider

    http, sid = client
    monkeypatch.setattr(settings, "cache_dir", tmp_path)
    monkeypatch.setattr(llm, "_provider", OllamaProvider())

    def offline(*args, **kwargs):
        raise error

    monkeypatch.setattr(httpx, "post", offline)
    doc = upload(http, sid, "offline.csv", b"FOB,24000", "CI")
    http.post(f"/documents/{doc['id']}/extract").raise_for_status()
    result = http.get(f"/documents/{doc['id']}").json()
    assert result["status"] == "failed"
    assert result["error"] == "AI model is offline. Start Ollama and click Retry."
    with SessionLocal() as db:
        event = db.scalar(select(m.AuditEvent).where(m.AuditEvent.action == "extract_failed",
                                                    m.AuditEvent.entity_id == doc["id"]))
        assert str(error) in json.loads(event.after_json)["raw_error"]
