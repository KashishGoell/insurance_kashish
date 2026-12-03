from datetime import timedelta

from insurance_common.utils import utcnow

from .conftest import ADMIN, CLIENT1, CLIENT2, FakePaymentClient

DESC = "Hail storm dented the roof and cracked the windshield badly."


def _days_ago(n):
    return str(utcnow().date() - timedelta(days=n))


def file(client, policy_id=10, amount=3000, headers=CLIENT1, **kw):
    body = {"policy_id": policy_id, "incident_date": _days_ago(5), "claim_type": "collision",
            "description": DESC, "amount_claimed": amount, **kw}
    return client.post("/api/claims", json=body, headers=headers)


def test_file_claim_forwards_user_token(client, fakes):
    r = file(client)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["status"] == "submitted" and c["claim_number"].startswith("CLM-")
    assert c["policy_number"] == "POL-AAA111" and c["fraud_score"] == 0
    assert c["events"][0]["status"] == "submitted" and c["events"][0]["actor"] == "user1@example.com"
    assert fakes[0].calls[-1][1] == CLIENT1["Authorization"].split()[1]


def test_file_claim_validation(client):
    assert file(client, policy_id=20).status_code == 404  # someone else's policy
    assert file(client, policy_id=11).status_code == 409  # not active
    assert file(client, policy_id=999).status_code == 404
    assert file(client, amount=20001).status_code == 422
    assert file(client, incident_date=_days_ago(-1)).status_code == 422  # future
    assert file(client, incident_date=_days_ago(200)).status_code == 422  # before policy start
    assert file(client, headers=ADMIN).status_code == 403


def test_fraud_flags_applied(client):
    c = file(client, policy_id=20, amount=4500, headers=CLIENT2, description="stolen").json()
    # >80% coverage (+30), within 30 days of start (+25), short description (+10)
    assert c["fraud_score"] == 65 and len(c["fraud_flags"]) == 3


def test_ownership_and_listing(client):
    cid = file(client).json()["id"]
    assert client.get(f"/api/claims/{cid}", headers=CLIENT2).status_code == 404
    assert client.get(f"/api/claims/{cid}", headers=CLIENT1).status_code == 200
    assert client.get(f"/api/claims/{cid}", headers=ADMIN).status_code == 200
    assert all(c["customer_id"] == 2 for c in client.get("/api/claims", headers=CLIENT2).json())
    assert any(c["id"] == cid for c in client.get("/api/claims?status=submitted", headers=ADMIN).json())


def test_review_and_approve_pays_out(client, fakes):
    cid = file(client, amount=3000).json()["id"]
    assert client.post(f"/api/claims/{cid}/review", headers=CLIENT1).status_code == 403
    assert client.post(f"/api/claims/{cid}/review", headers=ADMIN).json()["status"] == "under_review"
    assert client.post(f"/api/claims/{cid}/review", headers=ADMIN).status_code == 409

    r = client.post(f"/api/claims/{cid}/decision", headers=ADMIN,
                    json={"decision": "approve", "approved_amount": 2500, "notes": "ok"})
    c = r.json()
    assert r.status_code == 200 and c["status"] == "paid" and c["approved_amount"] == 2500
    assert c["decided_by"] == "user99@example.com"
    assert [e["status"] for e in c["events"]] == ["submitted", "under_review", "approved", "paid"]
    path, _token, body = fakes[1].payouts[-1]
    assert path == "/api/billing/payouts" and body["amount"] == 2500 and body["customer_id"] == 1
    assert client.post(f"/api/claims/{cid}/decision", headers=ADMIN, json={"decision": "reject"}).status_code == 409


def test_approve_guard_and_default_amount(client):
    cid = file(client, amount=20000).json()["id"]
    r = client.post(f"/api/claims/{cid}/decision", headers=ADMIN,
                    json={"decision": "approve", "approved_amount": 20000})
    assert r.status_code == 422  # max payable = coverage 20000 - deductible 500
    r = client.post(f"/api/claims/{cid}/decision", headers=ADMIN, json={"decision": "approve"})
    assert r.json()["approved_amount"] == 19500


def test_reject(client, fakes):
    cid = file(client).json()["id"]
    r = client.post(f"/api/claims/{cid}/decision", headers=ADMIN, json={"decision": "reject", "notes": "excluded"})
    assert r.json()["status"] == "rejected" and r.json()["decision_notes"] == "excluded"
    assert not fakes[1].payouts


def test_payout_failure_leaves_claim_undecided(client, monkeypatch):
    from claims_service import main

    cid = file(client).json()["id"]
    monkeypatch.setattr(main, "payment_client", FakePaymentClient(fail=True))
    assert client.post(f"/api/claims/{cid}/decision", headers=ADMIN, json={"decision": "approve"}).status_code == 503
    c = client.get(f"/api/claims/{cid}", headers=ADMIN).json()
    assert c["status"] == "submitted" and c["decided_by"] is None


def test_stats(client):
    file(client)
    assert client.get("/api/claims/stats", headers=CLIENT1).status_code == 403
    s = client.get("/api/claims/stats", headers=ADMIN).json()
    assert s["total"] >= 1 and "submitted" in s["by_status"] and s["total_claimed"] > 0
