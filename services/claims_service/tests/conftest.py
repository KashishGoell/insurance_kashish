import os

os.environ["DATABASE_URL"] = "sqlite://"

from datetime import timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from claims_service import main
from insurance_common.security import create_token
from insurance_common.utils import utcnow


def auth(sub, role="client"):
    return {"Authorization": f"Bearer {create_token(sub, f'user{sub}@example.com', f'User {sub}', role)}"}


CLIENT1, CLIENT2 = auth(1), auth(2)
ADMIN = auth(99, "admin")


class FakePolicyClient:
    def __init__(self):
        today = utcnow().date()
        term = {"start_date": str(today - timedelta(days=90)), "end_date": str(today + timedelta(days=275))}
        self.policies = {
            10: {"id": 10, "policy_number": "POL-AAA111", "customer_id": 1, "status": "active",
                 "coverage_amount": 20000.0, "deductible": 500.0, **term},
            11: {"id": 11, "policy_number": "POL-BBB222", "customer_id": 1, "status": "pending_payment",
                 "coverage_amount": 20000.0, "deductible": 500.0, **term},
            20: {"id": 20, "policy_number": "POL-CCC333", "customer_id": 2, "status": "active",
                 "coverage_amount": 5000.0, "deductible": 0.0,
                 "start_date": str(today - timedelta(days=10)), "end_date": str(today + timedelta(days=355))},
        }
        self.calls = []

    def get(self, path, token=None, **kw):
        self.calls.append((path, token))
        pid = int(path.rsplit("/", 1)[1])
        if pid not in self.policies:
            raise HTTPException(404, "Not found")
        return self.policies[pid]


class FakePaymentClient:
    def __init__(self, fail=False):
        self.payouts = []
        self.fail = fail

    def post(self, path, token=None, json=None, **kw):
        if self.fail:
            raise HTTPException(503, "Downstream service unavailable")
        self.payouts.append((path, token, json))
        return {"id": len(self.payouts), "payout_number": "PO-TEST01", **json}


@pytest.fixture()
def fakes(monkeypatch):
    policy, payment = FakePolicyClient(), FakePaymentClient()
    monkeypatch.setattr(main, "policy_client", policy)
    monkeypatch.setattr(main, "payment_client", payment)
    return policy, payment


@pytest.fixture()
def client(fakes):
    with TestClient(main.app) as c:
        yield c
