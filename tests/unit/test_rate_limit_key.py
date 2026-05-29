"""Rate-limit key precedence: tenant > JWT subject > client IP."""

from __future__ import annotations

import base64
import json
from types import SimpleNamespace

from starlette.requests import Request

from shared.security.rate_limit import rate_limit_key


def _make_request(headers: dict[str, str] | None, tenant_id: str | None = None) -> Request:
    raw_headers = [
        (k.lower().encode(), v.encode()) for k, v in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "headers": raw_headers,
        "client": ("203.0.113.7", 12345),
        "method": "GET",
        "path": "/",
    }
    request = Request(scope)  # type: ignore[arg-type]
    request._state = SimpleNamespace()  # type: ignore[attr-defined]
    if tenant_id:
        request.state.tenant_id = tenant_id
    return request


def _bearer(payload: dict) -> str:
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"Bearer header.{encoded}.signature"


def test_tenant_id_takes_precedence_over_jwt_subject() -> None:
    headers = {"Authorization": _bearer({"sub": "user-123"})}
    request = _make_request(headers, tenant_id="tnt_abc")
    assert rate_limit_key(request) == "tnt:tnt_abc"


def test_jwt_subject_used_when_no_tenant() -> None:
    headers = {"Authorization": _bearer({"sub": "user-123"})}
    request = _make_request(headers)
    assert rate_limit_key(request) == "sub:user-123"


def test_falls_back_to_client_ip_when_unauthenticated() -> None:
    request = _make_request(headers=None)
    key = rate_limit_key(request)
    assert key.startswith("ip:")
    assert "203.0.113.7" in key


def test_garbage_bearer_token_falls_back_to_ip() -> None:
    headers = {"Authorization": "Bearer not-a-jwt"}
    request = _make_request(headers)
    key = rate_limit_key(request)
    assert key.startswith("ip:")
