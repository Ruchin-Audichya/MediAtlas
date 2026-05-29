"""First-boot provisioning of a default tenant + API key.

Idempotent: if the tenant already exists with at least one active key, the
script prints a short note and exits without minting another key. Otherwise
it creates the tenant if needed, mints one API key, and prints a copy-paste
env block. The plaintext key is shown **exactly once** — it is not stored or
echoed back later.

Used by ``python -m mediatlas up`` and as a manual recovery tool when an
operator needs to mint a fresh key.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from shared.db.mongo import mongo_manager  # noqa: E402
from shared.models.enums import UserRole  # noqa: E402
from shared.repositories.tenant_repository import TenantRepository  # noqa: E402

DEFAULT_TENANT_NAME = "medifast"
DEFAULT_CONTACT_EMAIL = "ops@mediatlas.local"
DEFAULT_KEY_NAME = "medifast-default"


def _print_block(base_url: str, plaintext_key: str, prefix: str, fingerprint: str) -> None:
    print()
    print("─" * 72)
    print("MediAtlas tenant provisioned. Drop these env vars into the consuming app:")
    print("─" * 72)
    print(f"  MEDIATLAS_BASE_URL={base_url}")
    print(f"  MEDIATLAS_API_KEY={plaintext_key}")
    print()
    print(f"  Key prefix:      {prefix}")
    print(f"  Key fingerprint: {fingerprint}")
    print()
    print("This key will not be shown again. Store it somewhere safe.")
    print("─" * 72)


async def main() -> int:
    parser = argparse.ArgumentParser(description="Provision a tenant + API key for MediAtlas.")
    parser.add_argument("--tenant-name", default=DEFAULT_TENANT_NAME)
    parser.add_argument("--contact-email", default=DEFAULT_CONTACT_EMAIL)
    parser.add_argument("--key-name", default=DEFAULT_KEY_NAME)
    parser.add_argument("--force", action="store_true", help="Mint a new key even if one exists.")
    args = parser.parse_args()

    base_url = os.getenv("MEDIATLAS_BASE_URL", "http://localhost:8000")
    mongo_manager.connect()
    repo = TenantRepository(mongo_manager.db)
    try:
        tenant = await repo.find_tenant_by_name(args.tenant_name)
        if tenant is None:
            tenant = await repo.create_tenant(
                name=args.tenant_name,
                contact_email=args.contact_email,
            )
            print(f"[provision] created tenant {tenant['_id']} ({args.tenant_name})")
        else:
            print(f"[provision] tenant exists: {tenant['_id']} ({args.tenant_name})")

        existing = [k for k in await repo.list_keys_for_tenant(tenant["_id"]) if k.get("active")]
        if existing and not args.force:
            print(
                f"[provision] tenant already has {len(existing)} active key(s); "
                "skipping mint. Pass --force to mint another."
            )
            print(f"[provision] base url: {base_url}")
            return 0

        plaintext, key_doc = await repo.mint_key(
            tenant_id=tenant["_id"],
            name=args.key_name,
            role=UserRole.SERVICE,
        )
        _print_block(
            base_url,
            plaintext,
            key_doc["prefix"],
            f"sha256:{key_doc['fingerprint_hex']}",
        )
        return 0
    finally:
        await mongo_manager.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
