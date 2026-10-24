import os, tempfile

_db = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db}"
os.environ["AI_PROVIDER"] = "mock"

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def signup(c, email):
    c.post("/api/auth/register", json={"email": email, "password": "MyPass12345", "first_name": "T"})
    tok = c.post("/api/auth/login", json={"email": email, "password": "MyPass12345"}).json()
    return {"Authorization": f"Bearer {tok['access']}"}


@pytest.fixture(scope="module")
def shop(client):
    h = signup(client, "del@test.com")
    client.put("/api/business", headers=h, json={"name": "Shop", "phone": "01700000000", "default_delivery_charge": 60})
    p = client.post("/api/products", headers=h, json={"name": "Kurti", "price": 1000,
                    "variants": [{"label": "M", "stock_qty": 10}]}).json()
    return {"h": h, "pid": p["id"], "vid": p["variants"][0]["id"]}


def stock(client, shop):
    v = client.get(f"/api/products/{shop['pid']}", headers=shop["h"]).json()["variants"][0]
    return v["stock_qty"]


def make(client, shop, qty=2, lead_id=None):
    body = {"customer_name": "R", "phone": "01711111111", "address": "Dhaka, Road 1",
            "items": [{"variant_id": shop["vid"], "quantity": qty}]}
    if lead_id:
        body["lead_id"] = lead_id
    r = client.post("/api/orders", headers=shop["h"], json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_delete_pending_order_returns_stock(client, shop):
    before = stock(client, shop)
    oid = make(client, shop, 3)
    assert stock(client, shop) == before - 3
    assert client.delete(f"/api/orders/{oid}", headers=shop["h"]).status_code == 204
    assert stock(client, shop) == before                      # stock came back
    assert client.get(f"/api/orders/{oid}", headers=shop["h"]).status_code == 404
    assert client.delete(f"/api/orders/{oid}", headers=shop["h"]).status_code == 404  # already gone


def test_delete_cancelled_does_not_return_stock_twice(client, shop):
    before = stock(client, shop)
    oid = make(client, shop, 2)
    client.patch(f"/api/orders/{oid}/status", headers=shop["h"], json={"status": "cancelled"})
    assert stock(client, shop) == before
    assert client.delete(f"/api/orders/{oid}", headers=shop["h"]).status_code == 204
    assert stock(client, shop) == before                      # not before + 2


def test_delete_delivered_keeps_stock_sold(client, shop):
    before = stock(client, shop)
    oid = make(client, shop, 2)
    for s in ("confirmed", "shipped", "delivered"):
        assert client.patch(f"/api/orders/{oid}/status", headers=shop["h"], json={"status": s}).status_code == 200
    assert client.delete(f"/api/orders/{oid}", headers=shop["h"]).status_code == 204
    assert stock(client, shop) == before - 2                  # goods were sold, stock stays down


def test_delete_keeps_the_customer_and_other_sellers_cannot_delete(client, shop):
    lead = client.post("/api/leads", headers=shop["h"], json={"customer_name": "Rahim"}).json()
    oid = make(client, shop, 1, lead["id"])
    other = signup(client, "other@test.com")
    client.put("/api/business", headers=other, json={"name": "Other", "phone": "01800000000"})
    assert client.delete(f"/api/orders/{oid}", headers=other).status_code == 404
    assert client.get(f"/api/orders/{oid}", headers=shop["h"]).status_code == 200
    assert client.delete(f"/api/orders/{oid}", headers=shop["h"]).status_code == 204
    assert client.get(f"/api/leads/{lead['id']}", headers=shop["h"]).status_code == 200  # customer stays
    assert client.delete(f"/api/orders/{oid}").status_code == 401
