"""Service-key registry for trusted machine-to-machine consumers.

MediFast and any future service-to-service consumer authenticate to the
gateway with a long-lived random API key presented in the standard
``Authorization: Bearer <key>`` header alongside ``X-Client: <name>``.

Storage model
-------------
The plaintext key is never stored on this side. The registry holds only
``sha256(plaintext_key)`` (hex-encoded) — the *fingerprint*. This means the
fingerprint surfaced back to the consumer (via the ``X-Key-Fingerprint``
response header and ``GET /api/v1/auth/whoami``) is the same value they can
recompute locally to confirm they are using the key MediAtlas thinks they
are.

Format of ``MEDIATLAS_SERVICE_KEYS``
------------------------------------
A comma-separated list of records. Each record is ``name:fingerprint_hex:role``.
The role must be a valid ``UserRole`` value. Example::

    MEDIATLAS_SERVICE_KEYS=medifast-dev:abcd1234...:Service,medifast-prod:bcde2345...:Service

Verification is constant-time per stored key to avoid leaking timing
information about which slots are populated.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass
from functools import lru_cache

from shared.core.config import get_settings
from shared.models.enums import UserRole

logger = logging.getLogger(__name__)

_FINGERPRINT_HEX_LEN = 64  # sha256 -> 32 bytes -> 64 hex chars


@dataclass(frozen=True)
class ServiceKey:
    """A registered service consumer's identity."""

    name: str
    fingerprint_hex: str
    role: UserRole

    @property
    def fingerprint(self) -> str:
        """Public, prefixed form: ``sha256:<hex>``."""
        return f"sha256:{self.fingerprint_hex}"


def fingerprint_of(plaintext_key: str) -> str:
    """Compute the canonical fingerprint of a plaintext service key.

    Returned as lowercase hex without prefix; the public form with ``sha256:``
    prefix is built by ``ServiceKey.fingerprint``.
    """
    return hashlib.sha256(plaintext_key.encode("utf-8")).hexdigest()


def parse_registry(raw: str) -> dict[str, ServiceKey]:
    """Parse the CSV registry string into ``{name: ServiceKey}``.

    Malformed records are dropped with a warning rather than raising, so a
    typo in one entry does not prevent the service from starting with the
    rest of its key registry intact.
    """
    if not raw or not raw.strip():
        return {}
    keys: dict[str, ServiceKey] = {}
    for entry in raw.split(","):
        record = entry.strip()
        if not record:
            continue
        parts = record.split(":")
        if len(parts) != 3:
            logger.warning("malformed_service_key_entry", extra={"entry_parts": len(parts)})
            continue
        name, fingerprint_hex, role_value = (part.strip() for part in parts)
        fingerprint_hex = fingerprint_hex.lower()
        if not name or len(fingerprint_hex) != _FINGERPRINT_HEX_LEN:
            logger.warning("invalid_service_key_record", extra={"key_name": name})
            continue
        try:
            role = UserRole(role_value)
        except ValueError:
            logger.warning(
                "unknown_service_key_role",
                extra={"key_name": name, "role_value": role_value},
            )
            continue
        keys[name] = ServiceKey(name=name, fingerprint_hex=fingerprint_hex, role=role)
    return keys


@lru_cache(maxsize=1)
def _registry() -> dict[str, ServiceKey]:
    return parse_registry(get_settings().mediatlas_service_keys)


def reset_registry_cache() -> None:
    """Test hook: drop the cached registry so a new env value is picked up."""
    _registry.cache_clear()


def list_keys() -> list[ServiceKey]:
    """Return the loaded registry (without any plaintext, of course)."""
    return list(_registry().values())


def verify(plaintext_key: str) -> ServiceKey | None:
    """Constant-time match of ``plaintext_key`` against the registry.

    Returns the matching ``ServiceKey`` or ``None`` if no record matches.
    The comparison runs over every stored key (using ``hmac.compare_digest``)
    so total time is independent of which slot, if any, matches.
    """
    if not plaintext_key:
        return None
    candidate_fp = fingerprint_of(plaintext_key)
    matched: ServiceKey | None = None
    for key in _registry().values():
        if hmac.compare_digest(candidate_fp, key.fingerprint_hex):
            matched = key
    return matched
