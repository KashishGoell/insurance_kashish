import uuid
from datetime import date

from conftest import auth

from policy_service.main import add_months


def _new_policy(client, service, customer_id=1, product_code="AUTO-STD"):
    body = {
        "customer_id": customer_id,
        "customer_email": f"user{customer_id}@example.com",
        "product_code": product_code,
        "coverage_amount": 50000,
        "deductible": 500,
        "premium": 1234.567,
        "term_months": 12,
        "risk_data": {"driver_age": 30},
    }
    r = client.post("/api/policies", json=body, headers=service)
    assert r.status_code == 201, r.text
    return r.json()


def test_add_months():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 11, 15), 12) == date(2027, 11, 15)
    assert add_months(date(2026, 12, 1), 1) == date(2027, 1, 1)


def test_seed_products_public(client):
    r = client.get("/api/products")
    assert r.status_code == 200
    codes = {p["code"] for p in r.json()}
    assert {"AUTO-STD", "HOME-PLUS", "HEALTH-SILVER", "LIFE-TERM20"} <= codes
    p = client.get("/api/products/HOME-PLUS").json()
    assert p["line"] == "home" and p["base_rate"] == 350
    assert client.get("/api/products/NOPE").status_code == 404


def test_product_admin_crud(client, admin):
    code = f"TST-{uuid.uuid4().hex[:5].upper()}"
    body = {"code": code, "name": "Test", "line": "home", "description": "d", "base_rate": 100,
            "coverage_options": [1000], "deductible_options": [0]}
    assert client.post("/api/products", json=body, headers=auth(1)).status_code == 403
    assert client.post("/api/products", json=body, headers=admin).status_code == 201
    assert client.post("/api/products", json=body, headers=admin).status_code == 409

    r = client.patch(f"/api/products/{code}", json={"active": False, "base_rate": 120}, headers=admin)
    assert r.status_code == 200 and r.json()["active"] is False and r.json()["base_rate"] == 120
    assert code not in {p["code"] for p in client.get("/api/products").json()}
    assert code in {p["code"] for p in client.get("/api/products?include_inactive=true").json()}


def test_create_policy_requires_service_or_admin(client, service):
    body = {"customer_id": 1, "customer_email": "a@b.co", "product_code": "AUTO-STD",
            "coverage_amount": 50000, "deductible": 500, "premium": 100}
    assert client.post("/api/policies", json=body, headers=auth(1)).status_code == 403
    p = _new_policy(client, service)
    assert p["status"] == "pending_payment"
    assert p["line"] == "auto"
    assert p["premium"] == 1234.57
    assert p["policy_number"].startswith("POL-")
    assert p["end_date"] == add_months(date.fromisoformat(p["start_date"]), 12).isoformat()


def test_policy_ownership_and_listing(client, service, admin):
    p1 = _new_policy(client, service, customer_id=1)
    _new_policy(client, service, customer_id=2)

    assert client.get(f"/api/policies/{p1['id']}", headers=auth(1)).status_code == 200
    assert client.get(f"/api/policies/{p1['id']}", headers=auth(2)).status_code == 404
    assert client.get(f"/api/policies/{p1['id']}", headers=admin).status_code == 200

    mine = client.get("/api/policies", headers=auth(2)).json()
    assert mine and all(p["customer_id"] == 2 for p in mine)
    # clients cannot widen their view with filters
    assert all(p["customer_id"] == 2 for p in client.get("/api/policies?customer_id=1", headers=auth(2)).json())
    filtered = client.get("/api/policies?customer_id=1", headers=admin).json()
    assert filtered and all(p["customer_id"] == 1 for p in filtered)


def test_activate_and_cancel(client, service):
    p = _new_policy(client, service, customer_id=1)
    assert client.post(f"/api/policies/{p['id']}/activate", headers=auth(1)).status_code == 403
    r = client.post(f"/api/policies/{p['id']}/activate", headers=service)
    assert r.json()["status"] == "active"
    assert client.post(f"/api/policies/{p['id']}/activate", headers=service).status_code == 200  # idempotent

    assert client.post(f"/api/policies/{p['id']}/cancel", headers=auth(2)).status_code == 404
    r = client.post(f"/api/policies/{p['id']}/cancel", headers=auth(1))
    assert r.json()["status"] == "cancelled"
    assert client.post(f"/api/policies/{p['id']}/cancel", headers=auth(1)).status_code == 409
    assert client.post(f"/api/policies/{p['id']}/activate", headers=service).status_code == 409


def test_stats(client, service, admin):
    p = _new_policy(client, service, customer_id=3, product_code="HOME-PLUS")
    client.post(f"/api/policies/{p['id']}/activate", headers=service)
    assert client.get("/api/policies/stats", headers=auth(3)).status_code == 403
    s = client.get("/api/policies/stats", headers=admin).json()
    assert s["total"] >= 1
    assert s["by_status"].get("active", 0) >= 1
    assert s["by_line"].get("home", 0) >= 1
    assert s["active_premium"] > 0


def test_unauthenticated(client):
    assert client.get("/api/policies").status_code == 401
