"""Idempotent seed. Rates and FX are scenario values, labelled illustrative."""
import json
from datetime import date, datetime, timedelta

from sqlalchemy import select

from . import audit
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
    now = datetime.utcnow()
    deadlines = {"SHP-0142": now + timedelta(days=3), "SHP-0151": now + timedelta(hours=20)}
    with SessionLocal() as db:
        if db.scalar(select(m.Company)):
            placeholders = {"SHP-0142": datetime(2026, 12, 18, 18), "SHP-0151": datetime(2026, 12, 20, 18)}
            for ship in db.scalars(select(m.Shipment).where(m.Shipment.ref.in_(deadlines))):
                before = {"filing_deadline": ship.filing_deadline, "status": ship.status}
                if ship.filing_deadline == placeholders[ship.ref]:
                    ship.filing_deadline = deadlines[ship.ref]
                if ship.status == "open" and not db.scalar(select(m.Document.id).where(
                        m.Document.shipment_id == ship.id).limit(1)):
                    ship.status = "awaiting_documents"
                after = {"filing_deadline": ship.filing_deadline, "status": ship.status}
                if before != after:
                    audit.log(db, "system", "shipment.seed_update", "shipment", ship.id, before, after)
            db.commit()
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
                       incoterm="FOB", currency="USD", filing_deadline=deadlines["SHP-0142"]),
            m.Shipment(ref="SHP-0151", client_id=sahyadri.id, cargo_type="pharma",
                       product="Paracetamol Tablets IP 500 mg", origin_port="Nhava Sheva (INNSA)",
                       dest_port="Mombasa (KEMBA)", dest_country="Kenya", incoterm="FOB",
                       currency="USD", filing_deadline=deadlines["SHP-0151"]),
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
