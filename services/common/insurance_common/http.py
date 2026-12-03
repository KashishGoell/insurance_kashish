"""HTTP client for service-to-service calls with consistent error mapping."""
import logging

import httpx
from fastapi import HTTPException

log = logging.getLogger(__name__)


class ServiceClient:
    def __init__(self, base_url: str, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def request(self, method: str, path: str, token: str | None = None, **kwargs):
        headers = kwargs.pop("headers", {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        url = f"{self.base_url}{path}"
        try:
            resp = httpx.request(method, url, headers=headers, timeout=self.timeout, **kwargs)
        except httpx.HTTPError as exc:
            log.error("downstream unavailable %s %s: %s", method, url, exc)
            raise HTTPException(503, f"Downstream service unavailable: {self.base_url}") from exc
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except ValueError:
                detail = resp.text
            # 4xx are meaningful to the caller; 5xx become 502
            raise HTTPException(resp.status_code if resp.status_code < 500 else 502, detail)
        return resp.json() if resp.content else None

    def get(self, path: str, token: str | None = None, **kw):
        return self.request("GET", path, token, **kw)

    def post(self, path: str, token: str | None = None, **kw):
        return self.request("POST", path, token, **kw)

    def patch(self, path: str, token: str | None = None, **kw):
        return self.request("PATCH", path, token, **kw)
