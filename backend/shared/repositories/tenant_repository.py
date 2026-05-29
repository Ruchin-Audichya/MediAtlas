"""Persistence for tenants and API keys.

The fingerprint we store is ``sha256(plaintext_key)`` hex-encoded. We never
persist the plaintext. Lookups by fingerprint use a unique index for O(1)
match; a constant-time comparison is not required at the DB layer because
the fingerprint itself is unguessable without the plaintext.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.models.enums import UserRole
from shared.security.service_keys import fingerprint_of

# 32 url-safe bytes ≈ 43 base64url chars ≈ ~256 bits of entropy.
KEY_RAW_BYTES = 32
KEY_PREFIX = "ma"


def generate_api_key() -> tuple[str, str, str]:
    """Generate a new API key. Returns (plaintext, fingerprint_hex, public_prefix)."""
    secret = secrets.token_urlsafe(KEY_RAW_BYTES)
    plaintext = f"{KEY_PREFIX}_{secret}"
    return plaintext, fingerprint_of(plaintext), plaintext[: len(KEY_PREFIX) + 1 + 8]


class TenantRepository:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.db = db
        self.tenants = db.tenants
        self.keys = db.api_keys

    # ----- tenants -----------------------------------------------------------

    async def create_tenant(
        self,
        *,
        name: str,
        contact_email: str,
        plan: str = "free",
        rate_limit_override: str | None = None,
    ) -> dict[str, Any]:
        tenant_id = f"tnt_{secrets.token_hex(8)}"
        doc: dict[str, Any] = {
            "_id": tenant_id,
            "name": name,
            "contact_email": contact_email,
            "status": "active",
            "plan": plan,
            "rate_limit_override": rate_limit_override,
            "created_at": datetime.now(UTC),
        }
        await self.tenants.insert_one(doc)
        return doc

    async def find_tenant_by_id(self, tenant_id: str) -> dict[str, Any] | None:
        return await self.tenants.find_one({"_id": tenant_id})

    async def find_tenant_by_name(self, name: str) -> dict[str, Any] | None:
        return await self.tenants.find_one({"name": name})

    async def list_tenants(self) -> list[dict[str, Any]]:
        return [doc async for doc in self.tenants.find({})]

    async def set_tenant_status(self, tenant_id: str, status: str) -> None:
        await self.tenants.update_one({"_id": tenant_id}, {"$set": {"status": status}})

    # ----- api keys ----------------------------------------------------------

    async def mint_key(
        self,
        *,
        tenant_id: str,
        name: str,
        role: UserRole = UserRole.SERVICE,
    ) -> tuple[str, dict[str, Any]]:
        plaintext, fingerprint, prefix = generate_api_key()
        key_id = f"key_{secrets.token_hex(8)}"
        doc: dict[str, Any] = {
            "_id": key_id,
            "tenant_id": tenant_id,
            "name": name,
            "role": role.value,
            "fingerprint_hex": fingerprint,
            "prefix": prefix,
            "active": True,
            "last_used_at": None,
            "created_at": datetime.now(UTC),
            "revoked_at": None,
        }
        await self.keys.insert_one(doc)
        return plaintext, doc

    async def find_key_by_fingerprint(self, fingerprint_hex: str) -> dict[str, Any] | None:
        return await self.keys.find_one({"fingerprint_hex": fingerprint_hex})

    async def list_keys_for_tenant(self, tenant_id: str) -> list[dict[str, Any]]:
        return [doc async for doc in self.keys.find({"tenant_id": tenant_id})]

    async def revoke_key(self, key_id: str) -> None:
        await self.keys.update_one(
            {"_id": key_id},
            {"$set": {"active": False, "revoked_at": datetime.now(UTC)}},
        )

    async def touch_key(self, key_id: str) -> None:
        """Update ``last_used_at`` for the key. Best-effort; failures are ignored."""
        try:
            await self.keys.update_one(
                {"_id": key_id},
                {"$set": {"last_used_at": datetime.now(UTC)}},
            )
        except Exception:  # noqa: BLE001
            pass
