"""Generate the MediFast service-key handover file under ``.local/``.

Writes ``.local/medifast_keys.txt`` in the locked handshake format:

    medifast-dev=<plaintext>
    medifast-prod-placeholder=<plaintext>
    fingerprint-dev=sha256:<hex>
    fingerprint-prod=sha256:<hex>
    created_at=<ISO8601 UTC>
    expires_at=<ISO8601 UTC, ~1h after created_at>

Plaintext keys are 256 bits of cryptographically secure randomness
(``secrets.token_urlsafe(32)``), 43 URL-safe base64 chars. The fingerprint
is ``sha256(plaintext)`` lowercase hex with the canonical ``sha256:`` prefix.

The script also prints the matching ``MEDIATLAS_SERVICE_KEYS`` env line for
the developer to copy into ``.env``. Plaintext is never echoed to stdout —
only fingerprints — so a recorded shell session does not leak the keys.
"""

from __future__ import annotations

import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Ensure ``backend/`` is on the import path when this script is run directly.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from shared.security.service_keys import fingerprint_of  # noqa: E402

LOCAL_DIR = ROOT / ".local"
HANDOVER_FILE = LOCAL_DIR / "medifast_keys.txt"
TTL = timedelta(hours=1)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def main() -> int:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)

    dev_key = secrets.token_urlsafe(32)
    prod_key = secrets.token_urlsafe(32)
    dev_fp = fingerprint_of(dev_key)
    prod_fp = fingerprint_of(prod_key)

    created = datetime.now(UTC).replace(microsecond=0)
    expires = created + TTL

    body = (
        f"medifast-dev={dev_key}\n"
        f"medifast-prod-placeholder={prod_key}\n"
        f"fingerprint-dev=sha256:{dev_fp}\n"
        f"fingerprint-prod=sha256:{prod_fp}\n"
        f"created_at={_iso(created)}\n"
        f"expires_at={_iso(expires)}\n"
    )
    HANDOVER_FILE.write_text(body, encoding="utf-8")

    # Lock down on POSIX-like filesystems; on Windows this is a soft hint.
    try:
        HANDOVER_FILE.chmod(0o600)
    except (NotImplementedError, OSError):
        pass

    env_line = (
        f"MEDIATLAS_SERVICE_KEYS=medifast-dev:{dev_fp}:Service,"
        f"medifast-prod-placeholder:{prod_fp}:Service"
    )

    # Stdout reveals fingerprints only. Plaintext keys live in the .local file.
    print(f"Wrote {HANDOVER_FILE.relative_to(ROOT)}")
    print(f"  fingerprint-dev  = sha256:{dev_fp}")
    print(f"  fingerprint-prod = sha256:{prod_fp}")
    print(f"  created_at       = {_iso(created)}")
    print(f"  expires_at       = {_iso(expires)}")
    print()
    print("Add to .env (or paste into a one-shot shell when starting the gateway):")
    print(f"  {env_line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
