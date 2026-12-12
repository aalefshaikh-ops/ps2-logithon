"""Idempotent seed. RoDTEP rate and FX carry their official source_ref; documents are synthetic."""
import json
from datetime import date, datetime, timedelta

from sqlalchemy import select

from . import audit
from . import models as m
from .agent.channel import normalize_phone
from .config import settings
from .db import SessionLocal, init_db

RULE_SOURCE = "DGFT Appendix 4R, Notification 32/2024-25 dated 30.09.2024"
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


def _seed_history(db, clients, now):
    history = [
        ("Al Noor Foodstuff Trading LLC", "20079910", "0.5", "USD", "FOB", 165),
        ("Al Noor Foodstuff Trading LLC", "20079910", "0.5", "USD", "FOB", 122),
        ("Al Noor Foodstuff Trading LLC", "20079910", "0.5", "USD", "FOB", 79),
        ("Al Noor Foodstuff Trading LLC", "20079920", "0.48", "USD", "CIF", 35),
        ("Medico Health Distribution Ltd", "30049099", "37", "USD", "FOB", 145),
        ("Gulf Provisions Trading LLC", "20079910", "0.52", "AED", "CIF", 58),
    ]
    for number, (buyer, hs, price, currency, incoterm, days_ago) in enumerate(history, 1):
        ref = f"SYN-HIST-{number:02d}"
        if db.scalar(select(m.Shipment.id).where(m.Shipment.ref == ref)):
            continue
        client = clients[1] if number == 5 else clients[0]
        ship = m.Shipment(ref=ref, client_id=client.id, status="closed",
                          cargo_type="pharma" if number == 5 else "general",
                          product="Synthetic historical shipment", created_at=now - timedelta(days=days_ago))
        db.add(ship)
        db.flush()
        db.add_all([m.ShipmentField(shipment_id=ship.id, field_key=key, value=value, status="verified",
                                   updated_by="synthetic seed", updated_at=ship.created_at)
                    for key, value in {"buyer_name": buyer, "hs_code": hs, "unit_price": price,
                                       "currency": currency, "incoterm": incoterm}.items()])


def seed() -> None:
    init_db()
    demo_phone = normalize_phone(settings.demo_client_whatsapp)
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
            demo_clients = [db.scalar(select(m.Client).where(m.Client.name == name)) for name in
                            ("Konkan Agro Exports", "Sahyadri Pharma")]
            if demo_phone and demo_clients[0]:
                demo_clients[0].whatsapp_number = demo_phone
            if all(demo_clients):
                _seed_history(db, demo_clients, now)
            db.commit()
            return
        co = m.Company(name="Demo Forwarders", priority_weights_json=json.dumps(
            {"deadline": .30, "missing_docs": .25, "compliance": .20, "exposure": .15, "cargo": .10}))
        db.add(co)
        db.flush()
        konkan = m.Client(company_id=co.id, name="Konkan Agro Exports", whatsapp_number=demo_phone)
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
        db.add(m.RuleVersion(scheme="RoDTEP", hs_prefix=SAMPLE_HS, rate_pct=2.4,
                             effective_from=date(2024, 10, 10), source_ref=RULE_SOURCE,
                             note="Value cap not modelled; verify on dgft.gov.in"))
        db.add_all([m.CargoRequirement(cargo_type=c, required_doc_type=d, regulatory=r)
                    for c, d, r in CARGO_REQ])
        _seed_history(db, [konkan, sahyadri], now)
        db.commit()


if __name__ == "__main__":
    seed()
    print("seeded")
