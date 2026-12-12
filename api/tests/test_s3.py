import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.config import settings
from app.db import SessionLocal
from app.documents import sha256_hex
from app.engine.validate import DocumentSnapshot, FieldSnapshot, ShipmentSnapshot, validate
from app.llm import service as llm
from app.main import app


def compare_fields(**pairs):
    return [i for i in validate(ShipmentSnapshot([
        DocumentSnapshot(1, "CI", 1, {k: FieldSnapshot(v[0]) for k, v in pairs.items()}),
        DocumentSnapshot(2, "SB", 1, {k: FieldSnapshot(v[1]) for k, v in pairs.items()}),
    ], "general", {})) if i.kind == "mismatch"]


@pytest.mark.parametrize(("field", "right", "mismatch"), [
    ("fob_value", "100.4", False),
    ("fob_value", "100.6", True),
    ("gross_weight_kg", "101", False),
    ("gross_weight_kg", "101.1", True),
    ("quantity", "100.001", True),
    ("package_count", "101", True),
])
def test_numeric_tolerances(field, right, mismatch):
    found = compare_fields(**{field: ("100", right)})
    assert bool(found) == mismatch


def test_fuzzy_names_hs_lines_and_mixed_currency():
    assert compare_fields(buyer_name=("Al Noor Trading LLC", "AL NOOR TRADING L.L.C.")) == []
    issue, = compare_fields(hs_code=("20079910", "20079911"))
    assert (issue.severity, issue.note) == ("medium", "same heading, different tariff line")
    issue, = compare_fields(currency=("USD", "EUR"), total_value=("24000", "21600"),
                            fob_value=("24000", "21600"), unit_price=("0.50", "0.45"))
    assert issue.field_key == "currency"
    assert issue.majority_value is None and len(issue.values) == 2


@pytest.fixture
def sample_api(db_session, samples, monkeypatch):
    manifest = json.loads((samples.parent / "EXPECTED.json").read_text())["shipments"]
    extracted = {}
    monkeypatch.setattr(settings, "auto_extract", False)

    def fake_extract(doc, sha, *args, **kwargs):
        return extracted[sha], True

    monkeypatch.setattr(llm, "extract_fields", fake_extract)
    with TestClient(app) as client:
        def sample_upload(ref, filename, sid, *, extract=True, corrected=False):
            data = (samples.parent / ref / ("Corrected" if corrected else "") / filename).read_bytes()
            entry = manifest[ref]["documents"][filename]
            fields = {k: {"value": v, "confidence": 1, "page": 1, "source_snippet": None}
                      for k, v in entry["fields"].items()}
            if ref == "SHP-0142" and entry["doc_type"] == "SI":
                # The warm extraction cites packaging evidence for these two optional fields.
                fields["quantity"] = dict(fields["package_count"], source_snippet="Total Packages: 2,000")
                fields["unit"] = {"value": "carton", "confidence": .9, "page": None,
                                  "source_snippet": "24 tins per carton"}
                fields["hs_code"] = dict(fields["unit"], value=None, confidence=0, source_snippet=None)
                fields["fob_value"] = fields["hs_code"].copy()
            if corrected and entry["doc_type"] == "SB":
                fields["fob_value"]["value"] = 24000
            if corrected and entry["doc_type"] == "PL":
                fields["quantity"]["value"] = 48000
                fields["gross_weight_kg"]["value"] = 43000
            extracted[sha256_hex(data)] = fields
            result = client.post(f"/shipments/{sid}/documents", data={"doc_type": entry["doc_type"]},
                                 files={"file": (filename, data)}).raise_for_status().json()
            did = result["document"]["id"]
            if extract:
                client.post(f"/documents/{did}/extract").raise_for_status()
                assert client.get(f"/documents/{did}").json()["status"] == "extracted"
            return did

        yield client, manifest, sample_upload


def shipment(client, ref, cargo_type):
    return client.post("/shipments", json={"ref": ref, "cargo_type": cargo_type,
                                           "client_id": 1}).raise_for_status().json()["id"]


def open_findings(client, sid):
    return client.get(f"/shipments/{sid}/issues?status=open").raise_for_status().json()


def test_original_and_corrected_samples(sample_api):
    client, manifest, upload = sample_api
    ref = "SHP-0142"
    sid = shipment(client, "S3-0142", "general")
    ids = {name: upload(ref, name, sid) for name in manifest[ref]["documents"]}
    found = open_findings(client, sid)
    expected = {(e["kind"], e["field_key"]): e for e in manifest[ref]["planted_errors"]}
    assert len(found) == len(expected)
    assert {(i["kind"], i["field_key"]) for i in found} == expected.keys()
    for row in found:
        truth = expected[row["kind"], row["field_key"]]
        if row["kind"] == "mismatch":
            assert {v["doc_type"]: float(v["value"]) for v in row["values_json"]} == truth["values"]
        else:
            assert [v["doc_type"] for v in row["values_json"]] == truth["documents"]
        assert row["inr_impact"] == (5299.2 if row["field_key"] == "fob_value" else None)
    quantity = next(i for i in found if i["field_key"] == "quantity")
    assert quantity["majority_value"] == "48000"
    matrix = client.get(f"/shipments/{sid}/compare").json()
    assert [c["doc_type"] for c in matrix["columns"]] == ["PO", "CI", "PL", "SI", "SB"]
    assert matrix["columns"][1]["document_id"] == ids["Commercial_Invoice_scan.png"]
    rows = {r["field_key"]: r for r in matrix["rows"]}
    assert rows["quantity"]["status"] == "mismatch" and rows["quantity"]["issue_id"] == quantity["id"]
    assert rows["quantity"]["cells"]["SI"] is None
    assert rows["hs_code"]["status"] == "missing"
    si_fields = {f["field_key"]: f for f in client.get(f"/documents/{ids['Shipping_Instructions.eml']}/fields").json()}
    assert not si_fields["hs_code"]["needs_confirmation"] and "fob_value" not in si_fields

    sb = upload(ref, "Draft_Shipping_Bill.pdf", sid, corrected=True, extract=False)
    assert len(open_findings(client, sid)) == 4  # Upload alone cannot clear an unresolved comparison.
    client.post(f"/documents/{sb}/extract").raise_for_status()
    assert {f["field_key"] for f in open_findings(client, sid)} == {"quantity", "gross_weight_kg", "hs_code"}
    upload(ref, "Packing_List.xlsx", sid, corrected=True)
    assert [(f["kind"], f["field_key"]) for f in open_findings(client, sid)] == [("missing_field", "hs_code")]
    resolved = client.get(f"/shipments/{sid}/issues?status=resolved").json()
    assert {i["field_key"] for i in resolved if i["kind"] == "mismatch"} == {
        "quantity", "gross_weight_kg", "fob_value"}
    assert all(i["resolved_at"] for i in resolved)
    with SessionLocal() as db:
        events = list(db.scalars(select(m.AuditEvent).where(m.AuditEvent.action == "issue.resolve",
                                                         m.AuditEvent.actor == "system:revalidate")))
        assert {i["id"] for i in resolved} <= {e.entity_id for e in events}
    counts = client.get(f"/shipments/{sid}").json()["counts"]
    assert counts["docs_total"] == counts["docs_extracted"] == 8
    assert counts["open_issues_by_severity"] == {"high": 1, "medium": 0, "low": 0}
    assert counts["missing_documents"] == []


def test_pharma_licence_and_idempotent_dismissal(sample_api):
    client, manifest, upload = sample_api
    ref = "SHP-0151"
    sid = shipment(client, "S3-0151", "pharma")
    for name in manifest[ref]["documents"]:
        upload(ref, name, sid)
    issue, = open_findings(client, sid)
    assert (issue["kind"], issue["required_doc_type"], issue["severity"]) == (
        "missing_document", "DRUG_EXPORT_LICENCE", "high")
    iid = issue["id"]
    before = client.get(f"/shipments/{sid}/issues").json()
    for _ in range(2):
        assert client.post(f"/shipments/{sid}/validate").raise_for_status().json() == before
    assert client.post(f"/issues/{iid}/dismiss", json={"reason": "   "}).status_code == 422
    assert client.post(f"/issues/{iid}/dismiss", json={"reason": "Fixture review"}).json()["status"] == "dismissed"
    after = client.post(f"/shipments/{sid}/validate").json()
    assert [(i["id"], i["status"]) for i in after if i["status"] != "resolved"] == [(iid, "dismissed")]
    assert client.post(f"/issues/{iid}/suggest").status_code == 409
    assert client.post(f"/issues/{iid}/accept", json={"actor": "test"}).status_code == 409
    row = next(s for s in client.get("/shipments").json() if s["id"] == sid)
    assert row["open_issues"] == 0 and row["missing_documents"] == 1
    with SessionLocal() as db:
        event = db.scalar(select(m.AuditEvent).where(m.AuditEvent.action == "issue.dismiss",
                                                    m.AuditEvent.entity_id == iid))
        assert json.loads(event.after_json)["reason"] == "Fixture review"


def test_value_edit_reopens_dismissed_mismatch(sample_api):
    client, _, upload = sample_api
    ref = "SHP-0142"
    sid = shipment(client, "S3-reopen", "general")
    upload(ref, "Commercial_Invoice.pdf", sid)
    sb = upload(ref, "Draft_Shipping_Bill.pdf", sid)
    issue = next(i for i in open_findings(client, sid) if i["field_key"] == "fob_value")
    iid = issue["id"]
    client.post(f"/issues/{iid}/dismiss", json={"reason": "Acknowledged"}).raise_for_status()
    field = next(f for f in client.get(f"/documents/{sb}/fields").json() if f["field_key"] == "fob_value")
    client.patch(f"/extracted-fields/{field['id']}", json={"confirm": True}).raise_for_status()
    assert iid not in {i["id"] for i in open_findings(client, sid)}
    client.patch(f"/extracted-fields/{field['id']}", json={"confirm": True, "value": "21500"}).raise_for_status()
    assert iid in {i["id"] for i in open_findings(client, sid)}


def test_fix_approval_and_stable_resolution(sample_api, monkeypatch, tmp_path):
    from types import SimpleNamespace

    client, _, upload = sample_api
    ref = "SHP-0142"
    sid = shipment(client, "S5-FOB", "general")
    ci = upload(ref, "Commercial_Invoice.pdf", sid)
    sb = upload(ref, "Draft_Shipping_Bill.pdf", sid)
    monkeypatch.setattr(settings, "cache_dir", tmp_path)
    monkeypatch.setattr(llm, "_provider", SimpleNamespace(
        model="fixture-suggestions",
        chat=lambda messages: json.dumps({"suggested_value": "99999", "source_document_id": sb,
                                          "reason": "outside candidates"})))
    iid = next(i["id"] for i in open_findings(client, sid) if i["field_key"] == "fob_value")
    withheld = client.get(f"/shipments/{sid}/incentives").json()
    assert withheld["primary"]["status"] == "withheld"
    assert {t["result_inr"] for t in withheld["candidates"]} == {52992, 47692.8}
    suggested = client.post(f"/issues/{iid}/suggest").raise_for_status().json()
    assert (suggested["suggested_value"], suggested["suggestion_method"],
            suggested["suggestion_document_id"]) == ("24000", "rule", ci)
    approval = client.post(f"/issues/{iid}/accept", json={"actor": "desk"}).raise_for_status().json()["approval"]
    assert approval["status"] == "pending"
    assert approval["inr_impact"] == 5299.2
    rejected = client.post(f"/approvals/{approval['id']}/decide", json={
        "decision": "reject", "actor": "reviewer", "note": "Recheck"}).raise_for_status().json()
    assert rejected["issue"]["status"] == "open"
    approval = client.post(f"/issues/{iid}/accept", json={"actor": "desk"}).raise_for_status().json()["approval"]
    approved = client.post(f"/approvals/{approval['id']}/decide", json={
        "decision": "approve", "actor": "reviewer"}).raise_for_status().json()
    assert approved["issue"]["resolution_json"]["documents_needing_correction"] == ["SB"]
    assert client.get(f"/shipments/{sid}/incentives").json()["primary"]["result_inr"] == 52992
    assert next(r for r in client.get(f"/shipments/{sid}/record").json() if r["field_key"] == "fob_value")[
        "status"] == "approved"
    for _ in range(2):
        current = client.post(f"/shipments/{sid}/validate").raise_for_status().json()
        assert next(i for i in current if i["id"] == iid)["status"] == "resolved"
    history = client.get(f"/shipments/{sid}/priority-history").json()
    assert history and history[0]["after"]["score"] <= history[0]["before"]["score"]
    field = next(f for f in client.get(f"/documents/{sb}/fields").json() if f["field_key"] == "fob_value")
    client.patch(f"/extracted-fields/{field['id']}", json={"value": "21500", "confirm": True}).raise_for_status()
    assert iid in {i["id"] for i in open_findings(client, sid)}
    assert client.get(f"/shipments/{sid}/incentives").json()["primary"]["status"] == "withheld"


def test_non_money_fix_applies_without_approval(sample_api):
    client, _, upload = sample_api
    sid = shipment(client, "S5-weights", "general")
    for name in ("Packing_List.xlsx", "Draft_Shipping_Bill.pdf"):
        upload("SHP-0142", name, sid)
    iid = next(i["id"] for i in open_findings(client, sid) if i["field_key"] == "gross_weight_kg")
    result = client.post(f"/issues/{iid}/accept", json={"actor": "desk", "value": "43000"}).raise_for_status().json()
    assert result["approval"] is None and result["issue"]["status"] == "resolved"
    assert result["issue"]["resolution_json"]["method"] == "accepted_fix"


def test_generate_after_approvals(sample_api):
    from io import BytesIO
    import pdfplumber

    client, _, upload = sample_api
    sid = shipment(client, "S5-generated", "general")
    blocked = client.post(f"/shipments/{sid}/generate/CI")
    assert blocked.status_code == 409 and "fob_value" in blocked.json()["detail"]["missing"]
    for name in ("PO.pdf", "Commercial_Invoice.pdf", "Packing_List.xlsx",
                 "Draft_Shipping_Bill.pdf", "Shipping_Instructions.eml"):
        upload("SHP-0142", name, sid)
    assert set(client.get(f"/shipments/{sid}/generate/readiness").json()["CI"]["blocked"]) == {
        "fob_value", "hs_code", "quantity"}
    accepted = {"fob_value": "24000", "quantity": "48000", "hs_code": "20079910"}
    for row in open_findings(client, sid):
        if row["field_key"] not in accepted:
            continue
        approval = client.post(f"/issues/{row['id']}/accept", json={
            "value": accepted[row["field_key"]], "actor": "desk"}).raise_for_status().json()["approval"]
        client.post(f"/approvals/{approval['id']}/decide", json={
            "decision": "approve", "actor": "reviewer"}).raise_for_status()

    for doc_type in ("CI", "SB"):
        result = client.post(f"/shipments/{sid}/generate/{doc_type}").raise_for_status().json()
        assert result["channel"] == "generated" and result["version"] == 2
        pdf = client.get(f"/documents/{result['id']}/file").raise_for_status().content
        with pdfplumber.open(BytesIO(pdf)) as opened:
            assert "24,000.00" in opened.pages[0].extract_text()
            assert "Field provenance" in opened.pages[1].extract_text()
            if doc_type == "SB":
                assert "before ICEGATE filing" in opened.pages[0].extract_text()
    assert [i["field_key"] for i in open_findings(client, sid)] == ["gross_weight_kg"]
    assert all(c["version"] == 1 for c in client.get(f"/shipments/{sid}/compare").json()["columns"])


def test_search_reference_versions_and_timeline(sample_api):
    client, _, upload = sample_api
    sid = shipment(client, "S7-history", "general")
    ci = upload("SHP-0142", "Commercial_Invoice.pdf", sid)
    first = upload("SHP-0142", "Draft_Shipping_Bill.pdf", sid)
    second = upload("SHP-0142", "Draft_Shipping_Bill.pdf", sid, corrected=True)
    rows = client.get("/search", params={"q": 'Al Noor "Trading"', "buyer": "Al Noor", "hs": "200799",
                                         "doc_type": "CI"}).raise_for_status().json()
    found = next(r for r in rows if r["document_id"] == ci)
    assert found["type"] == "document" and "<mark>" in found["snippet"]
    found_normalized = client.get("/search", params={"q": "24000"}).raise_for_status().json()
    assert ci in {r["document_id"] for r in found_normalized}
    versions = client.get(f"/documents/{second}/versions").raise_for_status().json()
    assert [v["document_id"] for v in versions] == [first, second]
    assert versions[-1]["changed_fields"] == [{"field_key": "fob_value", "before": "21600", "after": "24000"}]
    reference = client.get(f"/shipments/{sid}/reference").raise_for_status().json()
    assert len(reference["shipments"]) == 4 and reference["buyer_name"] == "Al Noor Foodstuff Trading LLC"
    assert reference["flags"] == []
    field = next(f for f in client.get(f"/documents/{ci}/fields").json() if f["field_key"] == "hs_code")
    client.patch(f"/extracted-fields/{field['id']}", json={"value": "20079920", "confirm": True}).raise_for_status()
    reference = client.get(f"/shipments/{sid}/reference").raise_for_status().json()
    assert reference["flags"] == [{"field_key": "hs_code", "current_value": "20079920",
                                  "typical_value": "20079910"}]
    with SessionLocal() as db:
        db.add(m.Message(shipment_id=sid, client_id=1, channel="whatsapp", direction="in", body="Fixture message"))
        db.commit()
    timeline = client.get(f"/shipments/{sid}/timeline").raise_for_status().json()
    assert timeline[0]["type"] == "message" and timeline[0]["title"] == "Received whatsapp message"
    assert any(t.get("action") == "issue.resolve" for t in timeline)


def test_simulator_original_and_corrected_sb(sample_api, monkeypatch, samples):
    from types import SimpleNamespace
    from app.agent import handler

    client, manifest, upload = sample_api
    ref = "SHP-0142"
    sid = shipment(client, "S6-chat", "general")
    for name in ("PO.pdf", "Commercial_Invoice.pdf", "Packing_List.xlsx", "Shipping_Instructions.eml"):
        upload(ref, name, sid)
    monkeypatch.setattr(llm, "classify", lambda *args: (SimpleNamespace(doc_type="SB"), True))
    original = (samples / "Draft_Shipping_Bill.pdf").read_bytes()
    corrected = (samples / "Corrected/Draft_Shipping_Bill.pdf").read_bytes()
    fields = manifest[ref]["documents"]["Draft_Shipping_Bill.pdf"]["fields"]
    monkeypatch.setattr(llm, "extract_fields", lambda doc, sha, *args, **kwargs: (
        {k: {"value": (24000 if k == "fob_value" and sha == sha256_hex(corrected) else v),
             "confidence": 1, "page": 1, "source_snippet": None} for k, v in fields.items()}, True))
    handler._rate.clear()
    assert client.post("/chat/simulate", data={"client_id": 1, "text": "S6-chat"}).status_code == 202
    for pdf in (original, corrected):
        response = client.post("/chat/simulate", data={"client_id": 1},
                               files={"file": ("Draft_Shipping_Bill.pdf", pdf)})
        assert response.status_code == 202
    outbound = [m["body"] for m in client.get("/clients/1/messages").json()
                if m["direction"] == "out" and m["shipment_id"] == sid]
    checks = [m for m in outbound if "Still open" in m]
    assert len(checks) == 2
    assert all(k in checks[0] for k in ("FOB value", "quantity", "gross weight"))
    assert "CI says 24000, SB says 21600" in checks[0]
    assert "Resolved for" not in checks[0]
    assert "Resolved for S6-chat: fob value." in checks[1]
    assert "FOB value:" not in checks[1]
    issue = next(i for i in open_findings(client, sid) if i["field_key"] == "quantity")
    reply = client.post(f"/issues/{issue['id']}/request-from-client").raise_for_status().json()
    assert reply["channel"] == "simulated" and "quantity" in reply["body"]


def test_accept_keeps_canonical_fractional_candidate(sample_api):
    client, _, upload = sample_api
    sid = shipment(client, "number-fix-canonical", "general")
    upload("SHP-0142", "Commercial_Invoice.pdf", sid)
    sb = upload("SHP-0142", "Draft_Shipping_Bill.pdf", sid)
    fob = next(f for f in client.get(f"/documents/{sb}/fields").json() if f["field_key"] == "fob_value")
    client.patch(f"/extracted-fields/{fob['id']}", json={"confirm": True, "value": 1.234}).raise_for_status()
    issue = next(i for i in open_findings(client, sid) if i["field_key"] == "fob_value")
    approval = client.post(f"/issues/{issue['id']}/accept", json={"actor": "desk", "value": "1.234"})
    assert approval.raise_for_status().json()["approval"]["after_value"] == "1.234"
