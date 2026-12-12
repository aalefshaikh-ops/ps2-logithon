"""Run the synthetic holdout with an empty temporary cache and write measured results."""
import argparse
import hashlib
import json
import statistics
import tempfile
import time
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from app.config import ROOT
from app.engine.confidence import THRESHOLD, score_field
from app.engine.validate import DocumentSnapshot, FieldSnapshot, ShipmentSnapshot, validate
from app.fields import FIELD_KEYS, NUMERIC_FIELDS
from app.ingest import detect_format, ingest
from app.ingest.evidence import Evidence
from app.ingest.normalize import normalize_field
from app.llm import service

EVAL = ROOT / "samples" / "eval"


def extract(path, kind, cache, provider):
    raw = path.read_bytes()
    entry, _ = ingest(raw, kind)
    fields, hit = service.extract_fields(entry, hashlib.sha256(raw).hexdigest(), provider=provider,
                                         cache_dir=cache, strict=True)
    assert not hit, f"Unexpected cache hit for {path.name}"
    evidence = Evidence(raw, kind, entry.text)
    hint = evidence.numeric_hint(fields)
    normalized = {key: normalize_field(key, row["value"], hint) for key, row in fields.items()}
    output = {}
    for key, row in fields.items():
        measured = evidence.locate(key, normalized[key], row["page"], row["source_snippet"], hint)[0]
        confidence, _ = score_field(key, normalized, measured, row["confidence"],
                                    numeric_parse_failed=key in NUMERIC_FIELDS and row["value"] is not None
                                    and normalized[key] is None)
        output[key] = {"value": normalized[key], "raw": row["value"], "source": row["source_snippet"],
                       "confidence": confidence}
    return output


def truth_value(key, value):
    return normalize_field(key, Decimal(value) if key in NUMERIC_FIELDS and value is not None else value)


def compare(expected, predictions):
    observed = predictions or {}
    rows = []
    for key in FIELD_KEYS:
        want = truth_value(key, expected.get(key))
        field = observed.get(key, {})
        if want is None and field.get("raw") is None:
            continue
        got = field.get("value")
        correct = want is not None and want == got
        rows.append({"field": key, "expected": want, "actual": got, "raw": field.get("raw"),
                     "confidence": field.get("confidence", 0), "correct": correct})
    return rows


def detection(docs, planted, invoice_format):
    chosen = [d for d in docs if d["format"] in (invoice_format, "xlsx")]
    snapshots = [DocumentSnapshot(i, d["doc_type"], 1, {
        k: FieldSnapshot(v["value"], v["source"]) for k, v in d["predicted"].items()
    }, ready=not bool(d["error"])) for i, d in enumerate(chosen, 1)]
    drafts = validate(ShipmentSnapshot(snapshots, "general", {}))
    expected = {(r["kind"], r["field_key"]): r for r in planted}
    found, extra = [], []
    for issue in drafts:
        key = issue.kind, issue.field_key
        read = {v.doc_type: v.value for v in issue.values}
        row = {"kind": issue.kind, "field": issue.field_key, "actual_values": read}
        if key in expected:
            want = {doc: truth_value(issue.field_key, value)
                    for doc, value in expected[key]["values"].items()}
            found.append({**row, "expected_values": want, "evidence_exact": read == want})
        else:
            extra.append(row)
    present = {(r["kind"], r["field"]) for r in found}
    missed = [value for key, value in expected.items() if key not in present]
    return {"found": found, "missed": missed, "false_positives": extra}


def summarize(measurements):
    docs = [doc for shipment in measurements["shipments"].values() for doc in shipment["documents"]]
    formats = {}
    for kind in ("pdf", "scan", "xlsx"):
        selected = [doc for doc in docs if doc["format"] == kind]
        rows = [row for doc in selected for row in doc["rows"]]
        expected = [row for row in rows if row["expected"] is not None]
        times = [doc["seconds"] for doc in selected]
        formats[kind] = {"documents": len(selected), "correct": sum(row["correct"] for row in expected),
                         "expected": len(expected), "extras": len(rows) - len(expected),
                         "mean_seconds": statistics.mean(times) if times else None,
                         "max_seconds": max(times, default=None)}
    by_field = defaultdict(Counter)
    buckets = defaultdict(Counter)
    for doc in docs:
        for row in doc["rows"]:
            if row["expected"] is not None:
                key = (row["field"], doc["format"])
                by_field[key]["expected"] += 1
                by_field[key]["correct"] += int(row["correct"])
            bucket = "at_or_above" if row["confidence"] >= THRESHOLD else "below"
            buckets[bucket]["fields"] += 1
            buckets[bucket]["correct"] += int(row["correct"])
    detection_counts = {}
    for kind in ("pdf", "scan"):
        reports = [shipment[f"{kind}_issues"] for shipment in measurements["shipments"].values()]
        detection_counts[kind] = {key: sum(len(report[key]) for report in reports)
                                  for key in ("found", "missed", "false_positives")}
        detection_counts[kind]["evidence_exact"] = sum(row["evidence_exact"] for report in reports
                                                       for row in report["found"])
    fields = {}
    for (field_name, kind), totals in by_field.items():
        fields.setdefault(field_name, {})[kind] = dict(totals)
    return {"formats": formats, "fields": {key: fields[key] for key in FIELD_KEYS if key in fields},
            "calibration": dict(buckets), "issues": detection_counts,
            "mean_seconds": statistics.mean(doc["seconds"] for doc in docs),
            "max_seconds": max(doc["seconds"] for doc in docs)}


def evaluate(output):
    truth_path = EVAL / "eval_truth.json"
    truth = json.loads(truth_path.read_text())
    provider = service.get_provider()
    measurements = {"model": provider.model, "truth_sha256": hashlib.sha256(truth_path.read_bytes()).hexdigest(),
                    "confidence_threshold": THRESHOLD, "shipments": {}}
    with tempfile.TemporaryDirectory(prefix="exportalpha-holdout-cache-") as temp:
        for ref, sample in truth["shipments"].items():
            docs = []
            for name, entry in sample["documents"].items():
                path = EVAL / name
                start = time.perf_counter()
                error = None
                try:
                    results = extract(path, detect_format(name), Path(temp), provider)
                except Exception as exc:
                    results, error = {}, f"{type(exc).__name__}: {exc}"
                elapsed = time.perf_counter() - start
                rows = compare(entry["fields"], results)
                doc = {"file": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                       "format": entry["format"], "doc_type": entry["doc_type"], "seconds": elapsed,
                       "error": error, "rows": rows, "predicted": results}
                docs.append(doc)
                print(f"{name}: {sum(r['correct'] for r in rows)}/"
                      f"{sum(r['expected'] is not None for r in rows)} expected fields, {elapsed:.3f}s"
                      + (f" — {error}" if error else ""), flush=True)
            measurements["shipments"][ref] = {"documents": docs, "pdf_issues": detection(
                docs, sample["planted_errors"], "pdf"), "scan_issues": detection(
                docs, sample["planted_errors"], "scan")}
            output.write_text(json.dumps(measurements, indent=2) + "\n")
    measurements["summary"] = summarize(measurements)
    output.write_text(json.dumps(measurements, indent=2) + "\n")
    all_docs = [doc for row in measurements["shipments"].values() for doc in row["documents"]]
    all_times = [doc["seconds"] for doc in all_docs]
    print(f"{len(all_docs)} docs. Mean {statistics.mean(all_times):.3f}s, max {max(all_times):.3f}s.", flush=True)
    return measurements


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="JSON results path")
    args = parser.parse_args()
    evaluate(args.output)
