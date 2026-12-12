from datetime import datetime, timedelta
from decimal import Decimal

from app.engine.priority import score


def test_queue_order_and_filing_risk():
    now = datetime(2026, 12, 12)
    general = {"filing_deadline": now + timedelta(days=3), "cargo_type": "general",
               "missing_documents": ["CI", "PL", "PO", "SI"], "missing_regulatory": [],
               "open_issues": {"high": 0, "medium": 4, "low": 0}, "exposure_inr": Decimal(0),
               "document_count": 0}
    pharma = general | {"filing_deadline": now + timedelta(hours=20), "cargo_type": "pharma",
                        "missing_documents": ["DRUG_EXPORT_LICENCE"],
                        "missing_regulatory": ["DRUG_EXPORT_LICENCE"],
                        "open_issues": {"high": 1, "medium": 0, "low": 0}, "document_count": 5}
    clean = general | {"missing_documents": [], "open_issues": {"high": 1, "medium": 0, "low": 0},
                       "document_count": 6}
    findings = clean | {"open_issues": {"high": 3, "medium": 1, "low": 0}, "exposure_inr": Decimal("5299.20")}
    ranked = score(pharma, {}, now)
    assert ranked["level"] == "P0"
    assert ranked["next_action"] == "Obtain Drug Export Licence"
    assert ranked["score"] > score(general, {}, now)["score"]
    assert ranked["score"] > score(findings, {}, now)["score"]
    assert score(findings, {}, now)["level"] == "P2"
    assert score(clean, {}, now)["level"] == "P3"
    assert score(pharma, {"deadline": 0, "cargo": 1}, now)["override"]["min_level"] == "P0"
