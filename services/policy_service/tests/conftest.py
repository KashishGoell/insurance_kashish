import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient

from insurance_common.security import create_token
from policy_service.main import app


def auth(user_id: int, role: str = "client") -> dict:
    token = create_token(user_id, f"user{user_id}@example.com", f"User {user_id}", role)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def admin():
    return auth(99, "admin")


@pytest.fixture()
def service():
    return auth(0, "service")
