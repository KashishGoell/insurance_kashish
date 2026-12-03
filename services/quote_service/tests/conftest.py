import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from insurance_common.security import create_token
from quote_service import main
from quote_service.main import app

PRODUCTS = {
    "AUTO-STD": {"code": "AUTO-STD", "line": "auto", "base_rate": 1800, "active": True,
                 "coverage_options": [25000, 50000, 100000], "deductible_options": [0, 500, 1000]},
    "LIFE-TERM20": {"code": "LIFE-TERM20", "line": "life", "base_rate": 220, "active": True,
                    "coverage_options": [100000, 250000], "deductible_options": [0]},
    "OLD-PROD": {"code": "OLD-PROD", "line": "home", "base_rate": 100, "active": False,
                 "coverage_options": [100000], "deductible_options": [500]},
}


def auth(user_id: int, role: str = "client") -> dict:
    token = create_token(user_id, f"user{user_id}@example.com", f"User {user_id}", role)
    return {"Authorization": f"Bearer {token}"}


class FakePolicyClient:
    def __init__(self):
        self.created = []

    def get(self, path, token=None, **kw):
        if path.startswith("/api/products/"):
            code = path.rsplit("/", 1)[1]
            if code not in PRODUCTS:
                raise HTTPException(404, "Product not found")
            return PRODUCTS[code]
        policy_id = int(path.rsplit("/", 1)[1])
        return next(p for p in self.created if p["id"] == policy_id)

    def post(self, path, token=None, json=None, **kw):
        assert path == "/api/policies"
        policy = {"id": len(self.created) + 1, "policy_number": f"POL-{len(self.created) + 1:06d}",
                  "status": "pending_payment", **json}
        self.created.append({"token": token, **policy})
        return policy


class FakePaymentClient:
    def __init__(self):
        self.invoices = []
        self.fail_next = False

    def post(self, path, token=None, json=None, **kw):
        assert path == "/api/billing/invoices"
        if self.fail_next:
            self.fail_next = False
            raise HTTPException(503, "Downstream service unavailable")
        invoice = {"id": len(self.invoices) + 1, "invoice_number": f"INV-{len(self.invoices) + 1:06d}",
                   "status": "open", **json}
        self.invoices.append({"token": token, **invoice})
        return invoice


@pytest.fixture()
def fakes(monkeypatch):
    policy, payment = FakePolicyClient(), FakePaymentClient()
    monkeypatch.setattr(main, "policy_client", policy)
    monkeypatch.setattr(main, "payment_client", payment)
    return policy, payment


@pytest.fixture()
def client(fakes):
    with TestClient(app) as c:
        yield c
