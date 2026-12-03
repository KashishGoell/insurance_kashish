from datetime import timedelta

from conftest import auth

from insurance_common.security import decode_token
from quote_service import main
from quote_service.models import Quote

AUTO = {"product_code": "AUTO-STD", "coverage_amount": 50000, "deductible": 500,
        "risk_inputs": {"driver_age": 35, "accidents_last_5y": 0}}


def _quote(client, user_id=1, body=None):
    r = client.post("/api/quotes", json=body or AUTO, headers=auth(user_id))
    assert r.status_code == 201, r.text
    return r.json()


def test_create_quote(client):
    q = _quote(client)
    assert q["status"] == "open" and q["eligible"]
    assert q["premium"] == 900.0
    assert q["line"] == "auto"
    assert q["quote_number"].startswith("QTE-")
    assert q["customer_email"] == "user1@example.com"


def test_create_quote_validation(client):
    assert client.post("/api/quotes", json={**AUTO, "coverage_amount": 12345}, headers=auth(1)).status_code == 422
    assert client.post("/api/quotes", json={**AUTO, "deductible": 250}, headers=auth(1)).status_code == 422
    bad = {**AUTO, "risk_inputs": {"driver_age": "x"}}
    assert client.post("/api/quotes", json=bad, headers=auth(1)).status_code == 422
    assert client.post("/api/quotes", json={**AUTO, "product_code": "NOPE"}, headers=auth(1)).status_code == 404
    old = {"product_code": "OLD-PROD", "coverage_amount": 100000, "deductible": 500}
    assert client.post("/api/quotes", json=old, headers=auth(1)).status_code == 409
    assert client.post("/api/quotes", json=AUTO, headers=auth(9, "admin")).status_code == 403
    assert client.post("/api/quotes", json=AUTO).status_code == 401


def test_declined_quote_cannot_be_accepted(client):
    q = _quote(client, body={**AUTO, "risk_inputs": {"accidents_last_5y": 5}})
    assert q["status"] == "declined" and q["premium"] == 0 and not q["eligible"]
    assert client.post(f"/api/quotes/{q['id']}/accept", headers=auth(1)).status_code == 409


def test_ownership(client):
    q = _quote(client, user_id=1)
    assert client.get(f"/api/quotes/{q['id']}", headers=auth(2)).status_code == 404
    assert client.post(f"/api/quotes/{q['id']}/accept", headers=auth(2)).status_code == 404
    assert client.get(f"/api/quotes/{q['id']}", headers=auth(9, "admin")).status_code == 200
    assert all(x["customer_id"] == 2 for x in client.get("/api/quotes", headers=auth(2)).json())
    assert any(x["id"] == q["id"] for x in client.get("/api/quotes", headers=auth(9, "admin")).json())


def test_accept_flow(client, fakes):
    policy_fake, payment_fake = fakes
    q = _quote(client, user_id=1)
    r = client.post(f"/api/quotes/{q['id']}/accept", headers=auth(1))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["quote"]["status"] == "accepted"
    assert body["quote"]["policy_id"] == body["policy"]["id"]
    assert body["invoice"]["amount"] == q["premium"]
    assert body["invoice"]["policy_number"] == body["policy"]["policy_number"]
    # system calls use a service token, not the user's
    assert decode_token(policy_fake.created[-1]["token"]).role == "service"
    assert decode_token(payment_fake.invoices[-1]["token"]).role == "service"
    assert client.post(f"/api/quotes/{q['id']}/accept", headers=auth(1)).status_code == 409


def test_accept_retry_after_invoice_failure_reuses_policy(client, fakes):
    policy_fake, payment_fake = fakes
    q = _quote(client, user_id=1)
    payment_fake.fail_next = True
    assert client.post(f"/api/quotes/{q['id']}/accept", headers=auth(1)).status_code == 503
    assert len(policy_fake.created) == 1
    r = client.post(f"/api/quotes/{q['id']}/accept", headers=auth(1))
    assert r.status_code == 200
    assert len(policy_fake.created) == 1 and len(payment_fake.invoices) == 1


def test_expired_quote(client):
    q = _quote(client, user_id=1)
    with main.db.SessionLocal() as s:
        row = s.get(Quote, q["id"])
        # simulate SQLite returning a naive past timestamp
        row.expires_at = (row.expires_at - timedelta(days=31)).replace(tzinfo=None)
        s.commit()
    assert client.get(f"/api/quotes/{q['id']}", headers=auth(1)).json()["status"] == "expired"
    assert client.post(f"/api/quotes/{q['id']}/accept", headers=auth(1)).status_code == 409
