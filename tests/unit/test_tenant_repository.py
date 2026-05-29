"""Tests for tenant + API key minting and verification.

Uses an in-memory fake Mongo collection (just enough surface for the
repository) so the test runs without a live database.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

from shared.models.enums import UserRole
from shared.repositories.tenant_repository import TenantRepository, generate_api_key
from shared.security.service_keys import fingerprint_of


class _Cursor:
    def __init__(self, docs: list[dict]) -> None:
        self._docs = list(docs)

    def __aiter__(self) -> AsyncIterator[dict]:
        async def gen():
            for doc in self._docs:
                yield doc

        return gen()


class FakeCollection:
    """Tiny async dict-backed Mongo stand-in.

    Implements only the operations TenantRepository touches. Not a general
    drop-in replacement; lives in tests only.
    """

    def __init__(self) -> None:
        self.docs: dict[str, dict[str, Any]] = {}

    async def insert_one(self, doc: dict) -> None:
        if doc["_id"] in self.docs:
            raise RuntimeError("duplicate _id")
        self.docs[doc["_id"]] = dict(doc)

    async def find_one(self, query: dict) -> dict | None:
        for doc in self.docs.values():
            if all(doc.get(k) == v for k, v in query.items()):
                return dict(doc)
        return None

    def find(self, query: dict) -> _Cursor:
        matches = [
            dict(doc)
            for doc in self.docs.values()
            if all(doc.get(k) == v for k, v in query.items())
        ]
        return _Cursor(matches)

    async def update_one(self, query: dict, update: dict) -> None:
        for key, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                if "$set" in update:
                    doc.update(update["$set"])
                self.docs[key] = doc
                return


class FakeDB:
    def __init__(self) -> None:
        self.tenants = FakeCollection()
        self.api_keys = FakeCollection()


@pytest.mark.asyncio
async def test_generate_api_key_produces_distinct_values() -> None:
    a, fa, pa = generate_api_key()
    b, fb, pb = generate_api_key()
    assert a != b
    assert fa != fb
    assert a.startswith("ma_")
    assert b.startswith("ma_")
    # Prefix is a non-secret display value (first 11 chars: ma_ + 8 of secret).
    assert len(pa) == 11 and len(pb) == 11
    # Fingerprints are deterministic from the plaintext.
    assert fingerprint_of(a) == fa


@pytest.mark.asyncio
async def test_create_tenant_and_mint_key_round_trip() -> None:
    repo = TenantRepository(FakeDB())  # type: ignore[arg-type]
    tenant = await repo.create_tenant(name="medifast", contact_email="ops@x")
    assert tenant["_id"].startswith("tnt_")

    plaintext, key = await repo.mint_key(
        tenant_id=tenant["_id"], name="dev", role=UserRole.SERVICE
    )
    assert plaintext.startswith("ma_")
    assert key["tenant_id"] == tenant["_id"]
    assert key["active"] is True
    # Fingerprint stored is sha256(plaintext); plaintext is NOT stored.
    assert key["fingerprint_hex"] == fingerprint_of(plaintext)
    assert "plaintext" not in key

    found = await repo.find_key_by_fingerprint(key["fingerprint_hex"])
    assert found is not None
    assert found["_id"] == key["_id"]


@pytest.mark.asyncio
async def test_revoke_key_marks_inactive_and_lookup_still_works() -> None:
    repo = TenantRepository(FakeDB())  # type: ignore[arg-type]
    tenant = await repo.create_tenant(name="partner", contact_email="ops@x")
    plaintext, key = await repo.mint_key(tenant_id=tenant["_id"], name="dev")
    await repo.revoke_key(key["_id"])

    found = await repo.find_key_by_fingerprint(key["fingerprint_hex"])
    # We still find the row by fingerprint, but it's inactive — auth must
    # check ``active`` to reject a revoked key.
    assert found is not None
    assert found["active"] is False
    assert found["revoked_at"] is not None


@pytest.mark.asyncio
async def test_list_keys_returns_only_owned_tenant_keys() -> None:
    repo = TenantRepository(FakeDB())  # type: ignore[arg-type]
    a = await repo.create_tenant(name="a", contact_email="a@x")
    b = await repo.create_tenant(name="b", contact_email="b@x")
    await repo.mint_key(tenant_id=a["_id"], name="a-key")
    await repo.mint_key(tenant_id=a["_id"], name="a-key-2")
    await repo.mint_key(tenant_id=b["_id"], name="b-key")

    keys_a = await repo.list_keys_for_tenant(a["_id"])
    keys_b = await repo.list_keys_for_tenant(b["_id"])
    assert len(keys_a) == 2
    assert len(keys_b) == 1
    assert all(k["tenant_id"] == a["_id"] for k in keys_a)
    assert all(k["tenant_id"] == b["_id"] for k in keys_b)
