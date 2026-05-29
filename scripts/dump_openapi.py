"""Dump the gateway's OpenAPI 3.1 spec to a file.

Imports the FastAPI app and writes ``app.openapi()`` to the path passed as
the first CLI arg (defaults to ``.local/openapi.json``). Useful as a
pre-flight before booting Docker so the spec can be inspected without a
running gateway.

Skips Mongo connection by stubbing out the lifespan dependencies that need
network I/O. Only the route surface is required; lifespan side effects
aren't triggered during ``app.openapi()``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "services" / "gateway-service"))

# Avoid lifespan strict-secret check during a one-shot spec dump.
os.environ.setdefault("APP_ENV", "local")


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".local" / "openapi.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    from app.main import app  # noqa: E402 — relies on sys.path patch above

    spec = app.openapi()
    out.write_text(json.dumps(spec, indent=2, sort_keys=True), encoding="utf-8")
    info = spec.get("info", {})
    paths = sorted(spec.get("paths", {}).keys())
    print(f"Wrote {out.relative_to(ROOT)}")
    print(f"  openapi version = {spec.get('openapi')}")
    print(f"  info.version    = {info.get('version')}")
    print(f"  info.title      = {info.get('title')}")
    print(f"  paths           = {len(paths)}")
    for p in paths:
        print(f"    {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
