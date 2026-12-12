"""Upload the unchanged demo samples to a running ExportAlpha API."""
import json
import os
import time

import httpx

from .config import ROOT


def load():
    samples = ROOT / "samples"
    manifest = json.loads((samples / "EXPECTED.json").read_text())["shipments"]
    # The scan stays available for the live upload demonstration.
    manifest["SHP-0142"]["documents"].pop("Commercial_Invoice_scan.png", None)
    started = time.monotonic()
    with httpx.Client(base_url=os.getenv("DEMO_API_URL", "http://127.0.0.1:8000"), timeout=20) as api:
        def get(path):
            return api.get(path).raise_for_status().json()

        def post(path, **kwargs):
            return api.post(path, **kwargs).raise_for_status().json()

        shipments = {s["ref"]: s["id"] for s in get("/shipments")}
        targets = {}
        for ref, scenario in manifest.items():
            sid = shipments[ref]
            path = f"/shipments/{sid}"
            for name, expected in scenario["documents"].items():
                sample = samples / ref / name
                with sample.open("rb") as file:
                    post(f"{path}/documents", data={"doc_type": expected["doc_type"]},
                         files={"file": (name, file)})
            for doc in get(f"{path}/documents"):
                if doc["status"] == "failed":
                    post(f"/documents/{doc['id']}/extract")
            post(f"{path}/extract-all")
            targets[ref] = path
        pending = dict(targets)
        while pending:
            for ref, path in list(pending.items()):
                docs = get(f"{path}/documents")
                failures = [(doc["id"], doc["error"]) for doc in docs if doc["status"] == "failed"]
                if failures:
                    raise RuntimeError(f"{ref} extraction failed: {failures}")
                if len(docs) >= len(manifest[ref]["documents"]) and all(
                        d["status"] == "extracted" for d in docs):
                    print(f"{ref}: {len(docs)} extracted in {time.monotonic() - started:.2f} s", flush=True)
                    del pending[ref]
            if pending:
                if time.monotonic() - started > 600:
                    raise RuntimeError(f"Extraction timed out for {', '.join(pending)}")
                time.sleep(.15)


if __name__ == "__main__":
    load()
