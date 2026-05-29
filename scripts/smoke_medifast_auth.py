"""End-to-end smoke check for the MediFast service-key auth flow.

Boots a tiny in-process FastAPI app that re-uses the gateway's middleware,
error handlers, and auth dependency. Reads the freshly-generated dev key
out of ``.local/medifast_keys.txt`` and sends a request just like MediFast
will, then asserts:

  - 200 OK on a Consumer-grade route (Service role implicit)
  - X-Key-Fingerprint response header equals the imported fingerprint
  - X-Request-ID is echoed
  - whoami body returns the same prefixed fingerprint

This is a runnable diagnostic, not a unit test. It runs without Mongo,
without Redis, and without the rest of the gateway stack — pure auth path.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def _load_handover() -> dict[str, str]:
    handover = ROOT / ".local" / "medifast_keys.txt"
    if not handover.exists():
        raise SystemExit(
            "Run scripts/generate_medifast_keys.py first to produce the dev key."
        )
    pairs = {}
    for line in handover.read_text(encoding="utf-8").splitlines():
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        pairs[key.strip()] = value.strip()
    return pairs


def main() -> int:
    handover = _load_handover()
    dev_key = handover["medifast-dev"]
    expected_fp = handover["fingerprint-dev"]  # already sha256:<hex>
    dev_fp_hex = expected_fp.removeprefix("sha256:")

    # Configure the env-CSV registry the same way docker-compose will at boot.
    os.environ["MEDIATLAS_SERVICE_KEYS"] = f"medifast-dev:{dev_fp_hex}:Service"

    # Drop cached settings so the env value is honoured.
    from shared.core import config
    from shared.security import service_keys

    config.get_settings.cache_clear()
    service_keys.reset_registry_cache()

    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    from shared.core.errors import install_error_handlers, install_request_context
    from shared.models.enums import UserRole
    from shared.security.auth import get_current_claims, require_roles

    app = FastAPI(title="medifast-auth-smoke", version="1.0.0")
    install_request_context(app, service_name="smoke")
    install_error_handlers(app, service_name="smoke")

    @app.get("/protected")
    async def _protected(
        claims: dict = Depends(require_roles(UserRole.CONSUMER)),
    ) -> dict:
        return {"sub": claims["sub"], "role": claims["role"]}

    @app.get("/whoami")
    async def _whoami(claims: dict = Depends(get_current_claims)) -> dict:
        return {
            "auth_type": claims.get("auth_type"),
            "subject": claims.get("sub"),
            "role": claims["role"],
            "key_name": claims.get("key_name"),
            "fingerprint": (
                f"sha256:{claims['fingerprint']}"
                if claims.get("fingerprint")
                else None
            ),
        }

    client = TestClient(app)
    headers = {
        "Authorization": f"Bearer {dev_key}",
        "X-Client": "medifast",
        "X-Request-Id": "smoke-req-1",
    }

    print(">> GET /protected with the freshly-generated dev key")
    r = client.get("/protected", headers=headers)
    print(f"   status        = {r.status_code}")
    print(f"   body          = {json.dumps(r.json())}")
    print(f"   X-Key-Fingerprint = {r.headers.get('X-Key-Fingerprint')}")
    print(f"   X-Request-ID  = {r.headers.get('X-Request-ID')}")

    assert r.status_code == 200, "service-key bearer was rejected"
    assert r.json()["role"] == "Service"
    assert r.headers["X-Key-Fingerprint"] == expected_fp, "fingerprint mismatch"
    assert r.headers["X-Request-ID"] == "smoke-req-1"

    print()
    print(">> GET /whoami")
    r = client.get("/whoami", headers=headers)
    print(f"   status   = {r.status_code}")
    body = r.json()
    print(f"   body     = {json.dumps(body, indent=2)}")
    assert body["fingerprint"] == expected_fp, "whoami fingerprint mismatch"
    assert body["key_name"] == "medifast-dev"
    assert body["role"] == "Service"

    print()
    print("OK: auth + fingerprint round trip passes against the live key.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
