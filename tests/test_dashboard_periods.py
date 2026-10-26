import os, tempfile

_db = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db}"
os.environ["AI_PROVIDER"] = "mock"

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Order, utcnow


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_week_and_month_totals(client):
    client.post("/api/auth/register", json={"email": "p@test.com", "password": "MyPass12345", "first_name": "T"})
    tok = client.post("/api/auth/login", json={"email": "p@test.com", "password": "MyPass12345"}).json()
    h = {"Authorization": f"Bearer {tok['access']}"}
    client.put("/api/business", headers=h, json={"name": "Shop", "phone": "01700000000", "default_delivery_charge": 0})
    p = client.post("/api/products", headers=h, json={
        "name": "Kurti", "price": 1000, "variants": [{"label": "M", "stock_qty": 50}]}).json()
    vid = p["variants"][0]["id"]

    def make():
        r = client.post("/api/orders", headers=h, json={
            "customer_name": "x", "phone": "01711111111", "address": "Dhaka, Road 1",
            "items": [{"variant_id": vid, "quantity": 1}]})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    make()                      # today
    b, c = make(), make()
    with SessionLocal() as db:
        db.get(Order, b).created_at = utcnow() - timedelta(days=3)
        db.get(Order, c).created_at = utcnow() - timedelta(days=40)   # outside this month
        db.commit()

    s = client.get("/api/dashboard/summary", headers=h).json()
    assert s["orders_today"] == 1
    assert s["orders_today"] <= s["orders_week"] <= s["orders_month"] <= 2
    assert s["revenue_today"] == 1000
    assert s["revenue_today"] <= s["revenue_week"] <= s["revenue_month"] <= 2000
    assert "new_leads_week" in s and "new_leads_month" in s
