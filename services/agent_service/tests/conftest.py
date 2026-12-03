import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["AGENT_MODE"] = "mock"

import pytest
from fastapi.testclient import TestClient

from agent_service.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
