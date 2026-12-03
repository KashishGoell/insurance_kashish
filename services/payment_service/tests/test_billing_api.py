import logging

from payment_service import main

from .conftest import ADMIN, CLIENT1, CLIENT2, SERVICE, FakePolicyClient

CARD = {"card_number": "4242424242424242", "expiry": "12/39", "cvc": "123"}
DECLINE = {"card_number": "4000000000000002", "expiry": "12/39", "cvc": "123"}


def make_invoice(client, customer_id=1, amount=450.5, policy_id=7, headers=SERVICE):
    body = {"policy_id": policy_id, "policy_number": "POL-ABC123", "customer_id": customer_id, "amount": amount}
    return client.post("/api/billing/invoices", json=body, headers=headers)


def test_create_invoice_requires_service_or_admin(client):
    assert make_invoice(client, headers=CLIENT1).status_code == 403
    r = make_invoice(client)
    assert r.status_code == 201
    inv = r.json()
    assert inv["status"] == "open" and inv["invoice_number"].startswith("INV-") and inv["amount"] == 450.5
    assert make_invoice(client, headers=ADMIN).status_code == 201


def test_pay_invoice_activates_policy(client, policy):
    inv = make_invoice(client, policy_id=42).json()
    r = client.post(f"/api/billing/invoices/{inv['id']}/pay", json=CARD, headers=CLIENT1)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "paid" and body["paid_at"] and body["policy_activated"] is True
    assert body["payment"]["last4"] == "4242" and body["payment"]["payment_number"].startswith("PAY-")
    assert "4242424242424242" not in r.text
    path, token = policy.calls[-1]
    assert path == "/api/policies/42/activate" and token
    # already paid
    assert client.post(f"/api/billing/invoices/{inv['id']}/pay", json=CARD, headers=CLIENT1).status_code == 409


def test_declined_card(client, policy):
    inv = make_invoice(client).json()
    r = client.post(f"/api/billing/invoices/{inv['id']}/pay", json=DECLINE, headers=CLIENT1)
    assert r.status_code == 402
    assert not policy.calls
    invoices = client.get("/api/billing/invoices", headers=CLIENT1).json()
    assert next(i for i in invoices if i["id"] == inv["id"])["status"] == "open"


def test_invalid_card_is_422_without_echo(client, caplog):
    inv = make_invoice(client).json()
    bad = {**CARD, "card_number": "4242424242424241"}
    with caplog.at_level(logging.DEBUG):
        r = client.post(f"/api/billing/invoices/{inv['id']}/pay", json=bad, headers=CLIENT1)
    assert r.status_code == 422
    assert "4242424242424241" not in r.text and "4242424242424241" not in caplog.text


def test_pay_ownership(client):
    inv = make_invoice(client, customer_id=1).json()
    assert client.post(f"/api/billing/invoices/{inv['id']}/pay", json=CARD, headers=CLIENT2).status_code == 404
    assert client.post("/api/billing/invoices/99999/pay", json=CARD, headers=CLIENT1).status_code == 404
    assert client.post(f"/api/billing/invoices/{inv['id']}/pay", json=CARD, headers=ADMIN).status_code == 403


def test_activation_failure_keeps_payment(client, monkeypatch):
    monkeypatch.setattr(main, "policy_client", FakePolicyClient(fail=True))
    inv = make_invoice(client).json()
    r = client.post(f"/api/billing/invoices/{inv['id']}/pay", json=CARD, headers=CLIENT1)
    assert r.status_code == 200 and r.json()["status"] == "paid" and r.json()["policy_activated"] is False


def test_invoice_listing_scoped(client):
    make_invoice(client, customer_id=1)
    make_invoice(client, customer_id=2)
    assert all(i["customer_id"] == 2 for i in client.get("/api/billing/invoices", headers=CLIENT2).json())
    all_inv = client.get("/api/billing/invoices", headers=ADMIN).json()
    assert {1, 2} <= {i["customer_id"] for i in all_inv}
    only2 = client.get("/api/billing/invoices?customer_id=2", headers=ADMIN).json()
    assert only2 and all(i["customer_id"] == 2 for i in only2)


def test_payouts(client):
    body = {"claim_id": 501, "claim_number": "CLM-XYZ999", "customer_id": 1, "amount": 1200}
    assert client.post("/api/billing/payouts", json=body, headers=CLIENT1).status_code == 403
    r = client.post("/api/billing/payouts", json=body, headers=SERVICE)
    assert r.status_code == 201 and r.json()["payout_number"].startswith("PO-") and r.json()["status"] == "paid"
    assert client.post("/api/billing/payouts", json=body, headers=SERVICE).status_code == 409
    assert any(p["claim_id"] == 501 for p in client.get("/api/billing/payouts", headers=CLIENT1).json())
    assert not any(p["claim_id"] == 501 for p in client.get("/api/billing/payouts", headers=CLIENT2).json())
    assert any(p["claim_id"] == 501 for p in client.get("/api/billing/payouts", headers=ADMIN).json())


def test_stats(client):
    inv = make_invoice(client, amount=100).json()
    client.post(f"/api/billing/invoices/{inv['id']}/pay", json=CARD, headers=CLIENT1)
    make_invoice(client, amount=50)
    assert client.get("/api/billing/stats", headers=CLIENT1).status_code == 403
    s = client.get("/api/billing/stats", headers=ADMIN).json()
    assert s["premium_collected"] >= 100 and s["outstanding"] >= 50
    assert s["invoices_by_status"]["paid"] >= 1 and "payouts_total" in s
