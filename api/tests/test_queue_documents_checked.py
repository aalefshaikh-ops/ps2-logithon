import uuid

import pytest
from fastapi.testclient import TestClient

from app import models as m
from app.db import SessionLocal
from app.main import app


@pytest.fixture
def client(db_session):
    with TestClient(app) as c:
        yield c


def test_queue_counts_only_current_checked_documents(client, db_session):
    with SessionLocal() as db:
        ship = m.Shipment(ref=f"SHP-T{uuid.uuid4().hex[:6]}", client_id=db.query(m.Client.id).first()[0], cargo_type="general")
        db.add(ship)
        db.flush()

        def doc(doc_type, version=1, status="extracted", held=False):
            db.add(m.Document(shipment_id=ship.id, doc_type=doc_type, source_format="pdf", channel="web", file_path="/x",
                              sha256=uuid.uuid4().hex, version=version, status=status, held=held))
        doc("CI", 1)
        doc("CI", 2)                  # supersedes v1: one CI counts
        doc("PO")
        doc("SB", held=True)          # held for a wrong shipment: not cross-checked
        doc("PL", status="failed")    # not extracted: not cross-checked
        doc("OTHER")                  # not an export document
        db.commit()
        sid = ship.id
    try:
        row = next(r for r in client.get("/queue").json() if r["id"] == sid)
        assert row["documents_checked"] == 2
    finally:  # the shared test database must not keep this synthetic shipment (its held doc has no hold details)
        with SessionLocal() as db:
            db.query(m.Issue).filter_by(shipment_id=sid).delete()
            db.query(m.Document).filter_by(shipment_id=sid).delete()
            db.query(m.Shipment).filter_by(id=sid).delete()
            db.commit()
