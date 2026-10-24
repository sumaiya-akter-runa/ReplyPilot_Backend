import os, tempfile

_db = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db}"
os.environ["AI_PROVIDER"] = "mock"
os.environ["FREE_MONTHLY_AI_LIMIT"] = "5"

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def signup(c, email):
    r = c.post("/api/auth/register", json={"email": email, "password": "MyPass12345", "first_name": "T"})
    assert r.status_code == 201, r.text
    tok = c.post("/api/auth/login", json={"email": email, "password": "MyPass12345"}).json()
    return {"Authorization": f"Bearer {tok['access']}"}, tok


@pytest.fixture(scope="module")
def seller(client):
    h, tok = signup(client, "a@test.com")
    client.put("/api/business", headers=h, json={
        "name": "Karim Fashion", "phone": "01700000000",
        "delivery_policy": "Dhaka 60 Tk, outside 120 Tk", "default_delivery_charge": 60})
    p = client.post("/api/products", headers=h, json={
        "name": "Red Kurti", "price": 1200.50,
        "variants": [{"label": "M", "stock_qty": 5}, {"label": "L", "stock_qty": 1}]}).json()
    return {"h": h, "tok": tok, "product": p}


def test_health_and_auth(client, seller):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/register", json={"email": "a@test.com", "password": "MyPass12345"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "a@test.com", "password": "wrong"}).status_code == 401
    me = client.get("/api/auth/me", headers=seller["h"]).json()
    assert me["business"]["name"] == "Karim Fashion"
    r = client.post("/api/auth/refresh", json={"refresh": seller["tok"]["refresh"]})
    assert r.status_code == 200 and "access" in r.json()
    # an access token must not work as a refresh token and vice versa
    assert client.post("/api/auth/refresh", json={"refresh": seller["tok"]["access"]}).status_code == 401
    bad = {"Authorization": f"Bearer {seller['tok']['refresh']}"}
    assert client.get("/api/auth/me", headers=bad).status_code == 401


def test_weak_password_rejected(client):
    r = client.post("/api/auth/register", json={"email": "w@test.com", "password": "short"})
    assert r.status_code == 422


def test_ownership_isolation(client, seller):
    other, _ = signup(client, "b@test.com")
    pid = seller["product"]["id"]
    assert client.get(f"/api/products/{pid}", headers=other).status_code == 404
    assert client.patch(f"/api/products/{pid}", headers=other, json={"price": 1}).status_code == 404
    assert client.get("/api/products", headers=other).json() == []
    lead = client.post("/api/leads", headers=seller["h"], json={"customer_name": "Rahim"}).json()
    assert client.get(f"/api/leads/{lead['id']}", headers=other).status_code == 404
    assert client.post("/api/ai/reply", headers=other, json={"message": "hi", "lead_id": lead["id"]}).status_code == 404
    v = seller["product"]["variants"][0]["id"]
    r = client.post("/api/orders", headers=other, json={
        "customer_name": "X", "phone": "01711111111", "address": "Dhaka road 1",
        "items": [{"variant_id": v, "quantity": 1}]})
    assert r.status_code == 404


def test_order_total_stock_and_cancel(client, seller):
    h = seller["h"]
    vM, vL = [v["id"] for v in seller["product"]["variants"]]
    lead = client.post("/api/leads", headers=h, json={"customer_name": "Rahim", "status": "interested"}).json()
    body = {"lead_id": lead["id"], "customer_name": "Rahim", "phone": "01711111111",
            "address": "House 5, Road 2, Dhaka", "items": [{"variant_id": vM, "quantity": 2}]}
    o = client.post("/api/orders", headers=h, json=body)
    assert o.status_code == 201, o.text
    o = o.json()
    assert o["subtotal"] == 2401.0 and o["delivery_charge"] == 60.0 and o["total"] == 2461.0
    assert o["items"][0]["line_total"] == 2401.0
    stock = {v["id"]: v["stock_qty"] for v in client.get(f"/api/products/{seller['product']['id']}", headers=h).json()["variants"]}
    assert stock[vM] == 3
    assert client.get(f"/api/leads/{lead['id']}", headers=h).json()["status"] == "ordered"

    # not enough stock -> 409 and nothing changes
    r = client.post("/api/orders", headers=h, json={**body, "items": [{"variant_id": vL, "quantity": 2}]})
    assert r.status_code == 409
    stock = {v["id"]: v["stock_qty"] for v in client.get(f"/api/products/{seller['product']['id']}", headers=h).json()["variants"]}
    assert stock[vL] == 1

    # client cannot choose the price
    assert client.post("/api/orders", headers=h, json={**body, "items": [{"variant_id": vM, "quantity": 0}]}).status_code == 422

    # status flow + cancel gives stock back
    assert client.patch(f"/api/orders/{o['id']}/status", headers=h, json={"status": "delivered"}).status_code == 409
    assert client.patch(f"/api/orders/{o['id']}/status", headers=h, json={"status": "cancelled"}).status_code == 200
    stock = {v["id"]: v["stock_qty"] for v in client.get(f"/api/products/{seller['product']['id']}", headers=h).json()["variants"]}
    assert stock[vM] == 5
    assert client.patch(f"/api/orders/{o['id']}/status", headers=h, json={"status": "confirmed"}).status_code == 409


def test_low_stock_and_dashboard(client, seller):
    h = seller["h"]
    low = client.get("/api/products/low-stock", headers=h).json()
    assert any(x["label"] == "L" for x in low)
    d = client.get("/api/dashboard/summary", headers=h).json()
    assert d["low_stock_count"] >= 1 and "ordered" in d["leads_by_status"]
    assert d["orders_today"] == 0  # the only order was cancelled


def test_followups(client, seller):
    h = seller["h"]
    client.post("/api/leads", headers=h, json={"customer_name": "Due", "next_followup_at": "2020-01-01T00:00:00Z"})
    client.post("/api/leads", headers=h, json={"customer_name": "Future", "next_followup_at": "2999-01-01T00:00:00+06:00"})
    names = [l["customer_name"] for l in client.get("/api/leads/followups", headers=h).json()]
    assert "Due" in names and "Future" not in names


def test_ai_reply_and_feedback(client, seller):
    h = seller["h"]
    lead = client.post("/api/leads", headers=h, json={"customer_name": "Sumi"}).json()
    r = client.post("/api/ai/reply", headers=h, json={"message": "Red Kurti-r dam koto?", "lead_id": lead["id"]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert "1200.50" in j["reply"] and j["intent"] == "price_query" and not j["needs_seller_check"]
    msgs = client.get(f"/api/leads/{lead['id']}/messages", headers=h).json()
    assert msgs[0]["direction"] == "customer"

    r2 = client.post("/api/ai/reply", headers=h, json={"message": "Do you have blue saree?"}).json()
    assert r2["needs_seller_check"] is True

    fb = client.patch(f"/api/ai/drafts/{j['draft_id']}", headers=h, json={"final_text": j["reply"]}).json()
    assert fb["was_edited"] is False
    u = client.get("/api/usage", headers=h).json()
    assert u["used"] == 2 and u["drafts_sent_unedited"] == 1


def test_extract_order(client, seller):
    h = seller["h"]
    r = client.post("/api/ai/extract-order", headers=h, json={
        "message": "Red Kurti L size 1 ta nibo, number 01712345678"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["phone"] == "01712345678"
    it = j["items"][0]
    assert it["matched"] and it["variant_id"] and it["unit_price"] == 1200.5
    assert "address" in j["missing_fields"]


def test_usage_limit_enforced_server_side(client, seller):
    h = seller["h"]
    codes = [client.post("/api/ai/reply", headers=h, json={"message": "hello"}).status_code for _ in range(4)]
    assert 429 in codes  # limit is 5 total and 3 are already used


def test_number_guard_flags_invented_price():
    from app.services import ai_service as s
    res = s.ReplyResult(reply="Dam 999 taka")
    ctx = {"products": [{"price_bdt": "1200"}]}
    w = s._guard(res, ctx, "dam koto")
    assert res.needs_seller_check and w


# ---------- merged-in features ----------
def test_order_summary_text(client):
    h, _ = signup(client, "s@test.com")
    client.put("/api/business", headers=h, json={"name": "Sumi Shop", "payment_methods": "bKash", "default_delivery_charge": 60})
    p = client.post("/api/products", headers=h, json={"name": "Bag", "price": 500, "variants": [{"label": "Black", "stock_qty": 4}]}).json()
    o = client.post("/api/orders", headers=h, json={
        "customer_name": "Rina", "phone": "01722222222", "address": "Agrabad, Ctg",
        "items": [{"variant_id": p["variants"][0]["id"], "quantity": 2}]}).json()
    t = client.get(f"/api/orders/{o['id']}/summary", headers=h).json()["text"]
    assert "Bag (Black) x2 = 1000 Tk" in t and "Delivery: 60 Tk" in t and "Total: 1060 Tk" in t and "Payment: bKash" in t
    other, _ = signup(client, "s2@test.com")
    assert client.get(f"/api/orders/{o['id']}/summary", headers=other).status_code == 404


def test_active_only_filter(client):
    h, _ = signup(client, "f@test.com")
    p = client.post("/api/products", headers=h, json={"name": "Old", "price": 10}).json()
    client.post("/api/products", headers=h, json={"name": "New", "price": 20})
    client.delete(f"/api/products/{p['id']}", headers=h)
    assert [x["name"] for x in client.get("/api/products", headers=h).json()] == ["New"]
    allp = [x["name"] for x in client.get("/api/products?active_only=false", headers=h).json()]
    assert set(allp) == {"Old", "New"}


def test_refine_creates_new_draft_and_costs_usage(client):
    h, _ = signup(client, "r@test.com")
    client.put("/api/business", headers=h, json={"name": "R Shop"})
    client.post("/api/products", headers=h, json={"name": "Red Kurti", "price": 1200, "variants": [{"label": "M", "stock_qty": 5}]})
    d = client.post("/api/ai/reply", headers=h, json={"message": "Red Kurti dam koto?"}).json()
    r = client.post(f"/api/ai/reply/{d['draft_id']}/refine", headers=h, json={"instruction": "make it shorter"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["draft_id"] != d["draft_id"] and len(j["reply"]) <= len(d["reply"])
    assert j["usage"]["used"] == 2  # reply + refine
    assert len(client.get("/api/ai/drafts", headers=h).json()) == 2  # old draft kept
    other, _ = signup(client, "r2@test.com")
    assert client.post(f"/api/ai/reply/{d['draft_id']}/refine", headers=other, json={"instruction": "x"}).status_code == 404
    assert client.post(f"/api/ai/reply/{d['draft_id']}/refine", headers=h, json={"instruction": ""}).status_code == 422


def test_delete_order_rules(client):
    h, _ = signup(client, "d@test.com")
    p = client.post("/api/products", headers=h, json={"name": "Cap", "price": 100, "variants": [{"label": "One", "stock_qty": 10}]}).json()
    vid = p["variants"][0]["id"]

    def new_order():
        return client.post("/api/orders", headers=h, json={
            "customer_name": "Z", "phone": "01733333333", "address": "Road 1, Ctg",
            "items": [{"variant_id": vid, "quantity": 2}]}).json()["id"]

    def stock():
        return client.get(f"/api/products/{p['id']}", headers=h).json()["variants"][0]["stock_qty"]

    o = new_order()
    assert stock() == 8
    # in-progress orders cannot be deleted (stock would be lost)
    assert client.delete(f"/api/orders/{o}", headers=h).status_code == 409
    for st in ("confirmed", "shipped"):
        client.patch(f"/api/orders/{o}/status", headers=h, json={"status": st})
        assert client.delete(f"/api/orders/{o}", headers=h).status_code == 409
    # delivered -> deletable, stock stays consumed
    client.patch(f"/api/orders/{o}/status", headers=h, json={"status": "delivered"})
    other, _ = signup(client, "d2@test.com")
    assert client.delete(f"/api/orders/{o}", headers=other).status_code == 404  # not yours
    assert client.delete(f"/api/orders/{o}", headers=h).status_code == 204
    assert client.get(f"/api/orders/{o}", headers=h).status_code == 404
    assert stock() == 8

    # cancelled -> deletable, stock was already returned and stays correct
    o2 = new_order()
    assert stock() == 6
    client.patch(f"/api/orders/{o2}/status", headers=h, json={"status": "cancelled"})
    assert stock() == 8
    assert client.delete(f"/api/orders/{o2}", headers=h).status_code == 204
    assert stock() == 8
