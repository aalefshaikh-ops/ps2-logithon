"""Majority-first fix suggestions, checked against the planted errors in samples/EXPECTED.json."""
import json
from pathlib import Path

import pytest

from app.services import fixes

EXPECTED = json.loads((Path(__file__).resolve().parents[2] / "samples" / "EXPECTED.json").read_text())
PLANTED = {e["field_key"]: e for e in EXPECTED["shipments"]["SHP-0142"]["planted_errors"]}
DOCS = {d["doc_type"]: d["fields"] for d in EXPECTED["shipments"]["SHP-0142"]["documents"].values()}


class Liar:
    """A model that always picks the first (precedence) candidate: code must still enforce the majority."""
    model = "liar"

    def chat(self, messages, **_):
        cands = json.loads(messages[-1]["content"].split("<<<DOCUMENT_START>>>\n")[1].split("\n<<<")[0])
        return json.dumps({"suggested_value": cands[0]["value"], "source_document_id": cands[0]["document_id"],
                           "reason": "Highest precedence."})


@pytest.fixture(autouse=True)
def _provider(monkeypatch, tmp_path):
    monkeypatch.setattr(fixes.llm, "get_provider", lambda: Liar())
    monkeypatch.setattr(fixes.cache, "get", lambda k: None)
    monkeypatch.setattr(fixes.cache, "put", lambda k, v: None)


def cands(field, doc_types):
    return [{"document_id": i + 1, "doc_type": t, "value": str(DOCS[t][field]), "source_snippet": ""}
            for i, t in enumerate(doc_types)]


@pytest.mark.parametrize("field,kind", [("gross_weight_kg", "mismatch"), ("quantity", "mismatch")])
def test_majority_wins_over_precedence(field, kind):
    err = PLANTED[field]
    values = cands(field, list(err["values"]))
    value, doc_id, reason, method = fixes.propose(kind, "k", field, None, values)
    correct = max(set(err["values"].values()), key=list(err["values"].values()).count)
    assert float(value) == float(correct) and value != str(err["values"]["PL"])
    assert "documents agree" in reason and "PL" not in reason.split("(")[1]
    assert method in ("rule", "llm")  # rule when the model disagreed and was overridden


def test_two_document_conflict_uses_precedence():  # FOB: CI vs SB, no majority
    err = PLANTED["fob_value"]
    value, _, reason, _ = fixes.propose("mismatch", "k", "fob_value", None, cands("fob_value", ["CI", "SB"]))
    assert float(value) == 24000 == err["values"]["CI"] and "agree" not in reason


def test_missing_hs_comes_from_the_agreeing_documents():
    value, _, reason, _ = fixes.propose("missing_field", "k", "hs_code", None, cands("hs_code", ["CI", "SB"]))
    assert value == EXPECTED["shipments"]["SHP-0142"]["documents"]["Commercial_Invoice.pdf"]["fields"]["hs_code"]
    assert "2 of 2" in reason


def test_no_majority_on_three_way_split():
    values = [{"document_id": i, "doc_type": t, "value": v, "source_snippet": ""}
              for i, (t, v) in enumerate([("PL", "100"), ("SI", "200"), ("SB", "300")], 1)]
    assert fixes.majority("gross_weight_kg", values) is None
