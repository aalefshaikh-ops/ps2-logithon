import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(db_session):
    with TestClient(app) as c:
        yield c


def test_by_ref_found_and_case_insensitive(client):
    sid = client.get("/shipments").json()[0]
    ref = sid["ref"]
    assert client.get(f"/shipments/by-ref/{ref}").json() == {"id": sid["id"]}
    assert client.get(f"/shipments/by-ref/{ref.lower()}").json() == {"id": sid["id"]}


def test_by_ref_missing_is_404(client):
    response = client.get("/shipments/by-ref/SHP-9999")
    assert response.status_code == 404


def test_numeric_shipment_route_still_works(client):
    first = client.get("/shipments").json()[0]
    assert client.get(f"/shipments/{first['id']}").json()["ref"] == first["ref"]
