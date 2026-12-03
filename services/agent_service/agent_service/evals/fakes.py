"""In-memory stand-ins for downstream services, shared by evals and tests."""
import copy
from contextlib import contextmanager

from fastapi import HTTPException

from insurance_common.security import Principal

from ..harness import tools as tools_module

CLIENT = Principal(7, "cara@example.com", "Cara Client", "client", "tok-client")
OTHER_CLIENT = Principal(8, "otto@example.com", "Otto Other", "client", "tok-other")
ADMIN = Principal(1, "admin@insure.local", "Ada Admin", "admin", "tok-admin")


class FakeService:
    """Routes keyed by (METHOD, path); values are data or callables(kwargs) -> data. Missing route -> 404."""

    def __init__(self, routes: dict | None = None):
        self.routes = routes or {}
        self.calls: list[tuple] = []

    def request(self, method: str, path: str, token: str | None = None, **kw):
        self.calls.append((method, path, token, kw))
        value = self.routes.get((method, path))
        if value is None:
            raise HTTPException(404, f"Not found: {method} {path}")
        return value(kw) if callable(value) else copy.deepcopy(value)

    def get(self, path, token=None, **kw):
        return self.request("GET", path, token, **kw)

    def post(self, path, token=None, **kw):
        return self.request("POST", path, token, **kw)

    def patch(self, path, token=None, **kw):
        return self.request("PATCH", path, token, **kw)


SERVICE_NAMES = ("POLICY", "QUOTE", "CLAIMS", "PAYMENT")


@contextmanager
def fake_services(routes: dict[str, dict] | None = None):
    """Swap the tool module's ServiceClients for fakes; yields {name: FakeService}."""
    routes = routes or {}
    fakes = {name: FakeService(routes.get(name, {})) for name in SERVICE_NAMES}
    saved = {name: getattr(tools_module, name) for name in SERVICE_NAMES}
    try:
        for name, fake in fakes.items():
            setattr(tools_module, name, fake)
        yield fakes
    finally:
        for name, client in saved.items():
            setattr(tools_module, name, client)
