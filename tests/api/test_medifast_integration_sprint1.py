"""Sprint-1 integration tests for the MediFast contract.

Coverage:

- Service-key bearer authentication round trip + ``X-Key-Fingerprint`` echo.
- ``X-Client``-conditional error envelope for 401 / 403 / 404 / 422 paths.
- Service-key registry parsing edge cases.

These tests construct a minimal FastAPI app that re-uses the gateway's
middleware, error handlers, and auth dependency without booting Mongo. That
keeps them runnable in CI with no service dependencies.
"""

from __future__ import annotations

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from shared.core.errors import install_error_handlers, install_request_context
from shared.models.enums import UserRole
from shared.security import service_keys
from shared.security.auth import require_roles
from shared.security.service_keys import fingerprint_of


# A randomly-chosen plaintext used only by these tests; safe since the
# registry only ever stores its sha256 fingerprint.
_PLAINTEXT_KEY = "medifast-dev-test-key-do-not-use-in-prod"


@pytest.fixture(autouse=True)
def _service_key_registry(monkeypatch: pytest.MonkeyPatch):
    """Configure a single dev service key in the env registry for each test."""
    fp = fingerprint_of(_PLAINTEXT_KEY)
    monkeypatch.setenv(
        "MEDIATLAS_SERVICE_KEYS",
        f"medifast-dev:{fp}:Service",
    )
    from shared.core import config

    config.get_settings.cache_clear()
    service_keys.reset_registry_cache()
    yield
    config.get_settings.cache_clear()
    service_keys.reset_registry_cache()


@pytest.fixture
def app() -> FastAPI:
    application = FastAPI()
    install_request_context(application, service_name="test-gateway")
    install_error_handlers(application, service_name="test-gateway")

    @application.get("/protected")
    async def protected(
        claims: dict = Depends(require_roles(UserRole.CONSUMER)),
    ) -> dict:
        return {"sub": claims["sub"], "role": claims["role"]}

    @application.get("/admin-only")
    async def admin_only(
        claims: dict = Depends(require_roles(UserRole.ADMIN)),
    ) -> dict:
        return {"sub": claims["sub"]}

    @application.get("/explode")
    async def explode() -> dict:
        raise HTTPException(status_code=404, detail="missing thing")

    @application.get("/validated")
    async def validated(required: int) -> dict:
        return {"required": required}

    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


# ---------------------------------------------------------------------------
# Auth: service-key bearer + X-Key-Fingerprint echo
# ---------------------------------------------------------------------------


def test_service_key_grants_consumer_endpoints(client: TestClient) -> None:
    response = client.get(
        "/protected",
        headers={
            "Authorization": f"Bearer {_PLAINTEXT_KEY}",
            "X-Client": "medifast",
            "X-Request-Id": "req-test-1",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "Service"
    assert body["sub"] == "medifast-dev"
    # Fingerprint echo so the consumer can confirm the bound key.
    assert response.headers["X-Key-Fingerprint"] == f"sha256:{fingerprint_of(_PLAINTEXT_KEY)}"
    assert response.headers["X-Request-ID"] == "req-test-1"


def test_service_key_does_not_grant_admin_only(client: TestClient) -> None:
    response = client.get(
        "/admin-only",
        headers={
            "Authorization": f"Bearer {_PLAINTEXT_KEY}",
            "X-Client": "medifast",
        },
    )
    assert response.status_code == 403
    body = response.json()
    assert body["error"]["code"] == "FORBIDDEN"
    assert body["error"]["message"] == "Insufficient permissions"
    assert "request_id" in body["error"]


def test_invalid_bearer_returns_external_envelope(client: TestClient) -> None:
    response = client.get(
        "/protected",
        headers={
            "Authorization": "Bearer not-a-real-key",
            "X-Client": "medifast",
        },
    )
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "AUTH"
    assert "Invalid authentication token" in body["error"]["message"]
    # No fingerprint header on a failed match.
    assert "X-Key-Fingerprint" not in response.headers


# ---------------------------------------------------------------------------
# Error envelope: X-Client gates the shape
# ---------------------------------------------------------------------------


def test_error_envelope_only_for_external_clients(client: TestClient) -> None:
    external = client.get("/explode", headers={"X-Client": "medifast"})
    assert external.status_code == 404
    assert external.json()["error"]["code"] == "NOT_FOUND"

    internal = client.get("/explode")
    assert internal.status_code == 404
    body = internal.json()
    assert body["status"] == "error"
    assert body["error"]["type"] == "http_error"


def test_validation_error_uses_external_envelope(client: TestClient) -> None:
    response = client.get("/validated", headers={"X-Client": "medifast"})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION"
    assert isinstance(body["error"]["message"], str)
    assert "request_id" in body["error"]


# ---------------------------------------------------------------------------
# Service-key registry parsing edge cases
# ---------------------------------------------------------------------------


def test_registry_drops_malformed_records(monkeypatch: pytest.MonkeyPatch) -> None:
    fp = fingerprint_of("good-key")
    monkeypatch.setenv(
        "MEDIATLAS_SERVICE_KEYS",
        f"good:{fp}:Service,broken-record,bad:short:Service,bad-role:{fp}:Wizard",
    )
    from shared.core import config

    config.get_settings.cache_clear()
    service_keys.reset_registry_cache()
    keys = service_keys.list_keys()
    assert len(keys) == 1
    assert keys[0].name == "good"


def test_verify_returns_none_for_unknown_key() -> None:
    assert service_keys.verify("never-registered") is None


def test_verify_matches_registered_key() -> None:
    matched = service_keys.verify(_PLAINTEXT_KEY)
    assert matched is not None
    assert matched.name == "medifast-dev"
    assert matched.role == UserRole.SERVICE
    assert matched.fingerprint == f"sha256:{fingerprint_of(_PLAINTEXT_KEY)}"
