"""External-friendly path aliases for the gateway.

The handshake with MediFast locked these alternative paths alongside the
canonical ``/api/v1/...`` surface so consumer-facing URLs stay short:

  * ``GET /api/v1/inventory/search`` -> :func:`v1.routes.inventory`
  * ``GET /api/v1/substitutes``      -> :func:`v1.routes.substitute`
  * ``GET /api/v1/normalize``        -> :func:`v1.routes.medicine_resolve`

The ``/api/health`` short alias lives in :mod:`shared.core.health` because it
sits at the application root, not under ``/api/v1``.

These are thin re-exports. Each alias delegates to the canonical handler so
behaviour, caching, rate-limiting, auth, and metrics stay unified. No new
business logic lives here.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.api.v1 import routes as canonical
from shared.core.config import get_settings
from shared.db.mongo import get_mongo_db
from shared.models.enums import UserRole
from shared.schemas.common import PaginatedResponse
from shared.schemas.inventory import InventoryIntelligenceItem
from shared.schemas.medicine import MedicineResolveResponse
from shared.schemas.substitute import SubstituteResponse
from shared.security.auth import require_roles
from shared.security.rate_limit import limiter

router = APIRouter(tags=["aliases"])


@router.get("/inventory/search", response_model=PaginatedResponse[InventoryIntelligenceItem])
@limiter.limit(get_settings().api_rate_limit)
async def inventory_search(
    request: Request,
    medicine: str | None = None,
    pharmacy_id: str | None = None,
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> PaginatedResponse[InventoryIntelligenceItem]:
    """Alias of :func:`canonical.inventory` matching the public contract path."""
    return await canonical.inventory(
        request=request,
        medicine=medicine,
        pharmacy_id=pharmacy_id,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        page=page,
        page_size=page_size,
        claims=claims,
        db=db,
    )


@router.get("/substitutes", response_model=SubstituteResponse)
@limiter.limit(get_settings().api_rate_limit)
async def substitutes(
    request: Request,
    medicine: str = Query(min_length=2),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> SubstituteResponse:
    """Plural alias of :func:`canonical.substitute`."""
    return await canonical.substitute(
        request=request,
        medicine=medicine,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        claims=claims,
        db=db,
    )


class NormalizeResponse(BaseModel):
    """Compact normalization shape promised in the integration handshake.

    Mirrors :class:`shared.schemas.medicine.MedicineResolveResponse` but exposes
    the most common fields a consumer needs without the broader match list.
    """

    canonical: str | None
    generic: str | None
    salts: list[str]
    confidence: float
    schema_version: int = 1


@router.get("/normalize", response_model=NormalizeResponse)
@limiter.limit(get_settings().api_rate_limit)
async def normalize(
    request: Request,
    query: str = Query(min_length=1, alias="query"),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> NormalizeResponse:
    """Compact alias of :func:`canonical.medicine_resolve`.

    Returns the canonical resolved name, the generic / active ingredient, any
    salt strings carried on the top match, and a confidence score in
    ``[0.0, 1.0]``.
    """
    resolved: MedicineResolveResponse = await canonical.medicine_resolve(
        request=request,
        q=query,
        claims=claims,
    )
    top = resolved.matches[0] if resolved.matches else None
    salts: list[str] = []
    if top is not None:
        # The registry stores salt-style strings under ``aliases``; we surface
        # only the entries that look like dosing strings (contain "mg" or a
        # digit) so brand-name aliases are not mistaken for salts.
        salts = [
            alias
            for alias in top.aliases
            if "mg" in alias.lower() or any(ch.isdigit() for ch in alias)
        ]
    return NormalizeResponse(
        canonical=resolved.resolved_name,
        generic=top.active_ingredient if top else None,
        salts=salts,
        confidence=resolved.confidence,
    )
