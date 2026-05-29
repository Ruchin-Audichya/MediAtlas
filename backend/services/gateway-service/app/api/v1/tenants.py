"""Tenant + API key admin endpoints.

These endpoints are how new consumers (MediFast, partners, research projects)
get onto the platform: an Admin creates a tenant, mints an API key (returned
exactly once), and the consumer puts that key in ``Authorization: Bearer ...``.

All endpoints require Admin auth. Plaintext keys are returned only at
mint-time. Subsequent listings show the public prefix and fingerprint only.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from shared.db.mongo import get_mongo_db
from shared.models.enums import UserRole
from shared.repositories.tenant_repository import TenantRepository
from shared.schemas.tenant import (
    ApiKeyMintRequest,
    ApiKeyMintResponse,
    ApiKeyPublic,
    Tenant,
    TenantCreateRequest,
)
from shared.security.auth import require_roles

router = APIRouter(prefix="/tenants", tags=["tenants"])


def _tenant_to_public(doc: dict) -> Tenant:
    return Tenant(
        id=str(doc["_id"]),
        name=doc["name"],
        contact_email=doc["contact_email"],
        status=doc.get("status", "active"),
        plan=doc.get("plan", "free"),
        rate_limit_override=doc.get("rate_limit_override"),
        created_at=doc["created_at"],
    )


def _key_to_public(doc: dict) -> ApiKeyPublic:
    return ApiKeyPublic(
        id=str(doc["_id"]),
        tenant_id=doc["tenant_id"],
        name=doc["name"],
        role=UserRole(doc["role"]),
        prefix=doc["prefix"],
        fingerprint=f"sha256:{doc['fingerprint_hex']}",
        active=bool(doc["active"]),
        last_used_at=doc.get("last_used_at"),
        created_at=doc["created_at"],
        revoked_at=doc.get("revoked_at"),
    )


@router.post("", response_model=Tenant, status_code=status.HTTP_201_CREATED)
async def create_tenant(
    request: TenantCreateRequest,
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
    claims: dict = Depends(require_roles(UserRole.ADMIN)),
) -> Tenant:
    _ = claims
    repo = TenantRepository(db)
    try:
        doc = await repo.create_tenant(
            name=request.name,
            contact_email=str(request.contact_email),
            plan=request.plan,
            rate_limit_override=request.rate_limit_override,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Tenant name already exists"
        ) from exc
    return _tenant_to_public(doc)


@router.get("", response_model=list[Tenant])
async def list_tenants(
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
    claims: dict = Depends(require_roles(UserRole.ADMIN)),
) -> list[Tenant]:
    _ = claims
    repo = TenantRepository(db)
    return [_tenant_to_public(doc) for doc in await repo.list_tenants()]


@router.post(
    "/{tenant_id}/keys",
    response_model=ApiKeyMintResponse,
    status_code=status.HTTP_201_CREATED,
)
async def mint_key(
    tenant_id: str,
    request: ApiKeyMintRequest,
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
    claims: dict = Depends(require_roles(UserRole.ADMIN)),
) -> ApiKeyMintResponse:
    _ = claims
    repo = TenantRepository(db)
    tenant = await repo.find_tenant_by_id(tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    plaintext, doc = await repo.mint_key(tenant_id=tenant_id, name=request.name, role=request.role)
    return ApiKeyMintResponse(key=plaintext, api_key=_key_to_public(doc))


@router.get("/{tenant_id}/keys", response_model=list[ApiKeyPublic])
async def list_keys(
    tenant_id: str,
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
    claims: dict = Depends(require_roles(UserRole.ADMIN)),
) -> list[ApiKeyPublic]:
    _ = claims
    repo = TenantRepository(db)
    return [_key_to_public(doc) for doc in await repo.list_keys_for_tenant(tenant_id)]


@router.delete(
    "/{tenant_id}/keys/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def revoke_key(
    tenant_id: str,
    key_id: str,
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
    claims: dict = Depends(require_roles(UserRole.ADMIN)),
) -> Response:
    _ = claims, tenant_id  # tenant scoping is enforced by repository on lookup if needed
    await TenantRepository(db).revoke_key(key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Tiny helper kept here for tests that want to format a datetime consistently.
def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None
