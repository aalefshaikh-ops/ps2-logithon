"""Idempotent seed. Rates and FX are scenario values, labelled illustrative."""
import json
from datetime import date, datetime

from sqlalchemy import select

from . import models as m
from .db import SessionLocal, init_db

RULE_SOURCE = "Scenario rate - verify current Appendix 4R before filing"
SAMPLE_HS = "20079910"  # SHP-0142 sample HS (synthetic, format-valid)
CARGO_REQ = [
    ("general", "PO", False), ("general", "CI", False), ("general", "PL", False), ("general", "SI", False),
    ("pharma", "PO", False), ("pharma", "CI", False), ("pharma", "PL", False), ("pharma", "SI", False),
    ("pharma", "DRUG_EXPORT_LICENCE", True),
    ("chemicals", "PO", False), ("chemicals", "CI", False), ("chemicals", "PL", False),
    ("chemicals", "SI", False), ("chemicals", "MSDS", False),
    ("food", "PO", False), ("food", "CI", False), ("food", "PL", False), ("food", "SI", False),
    ("food", "HEALTH_CERT", False),
]


def seed() -> None:
    init_db()
    with SessionLocal() as db:
        if db.scalar(select(m.Company)):
            return
        co = m.Company(name="Demo Forwarders", priority_weights_json=json.dumps(
            {"deadline": .30, "missing_docs": .25, "compliance": .20, "exposure": .15, "cargo": .10}))
        db.add(co)
        db.flush()
        konkan = m.Client(company_id=co.id, name="Konkan Agro Exports")
        sahyadri = m.Client(company_id=co.id, name="Sahyadri Pharma")
        db.add_all([konkan, sahyadri])
        db.flush()
        db.add_all([
            m.Shipment(ref="SHP-0142", client_id=konkan.id, cargo_type="general",
                       product="Alphonso Mango Pulp", origin_port="Nhava Sheva (INNSA)",
                       dest_port="Jebel Ali (AEJEA)", dest_country="United Arab Emirates",
                       incoterm="FOB", currency="USD", filing_deadline=datetime(2026, 12, 18, 18, 0)),
            m.Shipment(ref="SHP-0151", client_id=sahyadri.id, cargo_type="pharma",
                       product="Paracetamol Tablets IP 500 mg", origin_port="Nhava Sheva (INNSA)",
                       dest_port="Mombasa (KEMBA)", dest_country="Kenya", incoterm="FOB",
                       currency="USD", filing_deadline=datetime(2026, 12, 20, 18, 0)),
        ])
        db.add(m.RuleVersion(scheme="RoDTEP", hs_prefix=SAMPLE_HS, rate_pct=0.45,
                             effective_from=date(2026, 3, 23), source_ref=RULE_SOURCE,
                             note="illustrative"))
        db.add_all([m.CargoRequirement(cargo_type=c, required_doc_type=d, regulatory=r)
                    for c, d, r in CARGO_REQ])
        db.commit()


if __name__ == "__main__":
    seed()
    print("seeded")
