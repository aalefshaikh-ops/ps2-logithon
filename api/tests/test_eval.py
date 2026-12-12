import json

from app.fields import REQUIRED_FIELDS
from scripts.run_eval import EVAL, compare, detection, summarize


def test_eval_manifest_and_metric_denominators():
    shipments = json.loads((EVAL / "eval_truth.json").read_text())["shipments"]
    assert len(shipments) == 4
    rows = {}
    for ref, shipment in shipments.items():
        assert len(shipment["planted_errors"]) == 2
        documents = []
        for name, doc in shipment["documents"].items():
            field_truth = doc["fields"]
            assert (EVAL / name).exists()
            assert set(REQUIRED_FIELDS[doc["doc_type"]]) <= field_truth.keys()
            predicted = {r["field"]: {"value": r["expected"], "raw": r["expected"],
                                      "confidence": 1, "source": None}
                         for r in compare(field_truth, {})}
            if doc["format"] == "scan":
                predicted["quantity"] = {"value": None, "raw": None, "confidence": 0, "source": None}
                predicted["package_count"] = {"value": "5", "raw": "5", "confidence": .8, "source": None}
            documents.append({"format": doc["format"], "doc_type": doc["doc_type"],
                              "rows": compare(field_truth, predicted), "seconds": 1,
                              "error": None, "predicted": predicted})
        rows[ref] = {"documents": documents}
        for kind in ("pdf", "scan"):
            rows[ref][f"{kind}_issues"] = detection(documents, shipment["planted_errors"], kind)
    measured = summarize({"shipments": rows})
    assert measured["issues"]["pdf"] == {"found": 8, "missed": 0, "false_positives": 0, "evidence_exact": 8}
    assert measured["issues"]["scan"]["missed"] == 4
    assert measured["formats"]["scan"]["extras"] == 4
    assert measured["calibration"]["below"] == {"fields": 4, "correct": 0}
    assert measured["formats"]["scan"]["expected"] - measured["formats"]["scan"]["correct"] == 4
