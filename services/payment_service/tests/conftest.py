import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from insurance_common.security import create_token
from payment_service import main


def auth(sub, role="client"):
    return {"Authorization": f"Bearer {create_token(sub, f'user{sub}@example.com', f'User {sub}', role)}"}


CLIENT1, CLIENT2 = auth(1), auth(2)
ADMIN = auth(99, "admin")
SERVICE = auth(0, "service")


class FakePolicyClient:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def post(self, path, token=None, **kw):
        self.calls.append((path, token))
        if self.fail:
            raise HTTPException(503, "Downstream service unavailable")
        return {"status": "active"}


@pytest.fixture()
def policy(monkeypatch):
    fake = FakePolicyClient()
    monkeypatch.setattr(main, "policy_client", fake)
    return fake


@pytest.fixture()
def client(policy):
    with TestClient(main.app) as c:
        yield c
