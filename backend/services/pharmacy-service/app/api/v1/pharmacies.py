from fastapi import APIRouter, Depends, Query, Request
from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.core.config import get_settings
from shared.db.mongo import get_mongo_db
from shared.models.enums import UserRole
from shared.repositories.pharmacy_repository import PharmacyRepository, document_to_pharmacy
from shared.schemas.common import PaginatedResponse
from shared.schemas.pharmacy import NearbyPharmacyResponse, Pharmacy
from shared.security.auth import require_roles
from shared.security.rate_limit import limiter

router = APIRouter(prefix="/pharmacies", tags=["pharmacies"])


@router.get("", response_model=PaginatedResponse[Pharmacy])
@limiter.limit(get_settings().api_rate_limit)
async def list_pharmacies(
    request: Request,
    city: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> PaginatedResponse[Pharmacy]:
    _ = claims
    query = {"city": city} if city else {}
    total = await db.pharmacies.count_documents(query)
    cursor = (
        db.pharmacies.find(query)
        .sort([("rating", -1), ("name", 1)])
        .skip((page - 1) * page_size)
        .limit(page_size)
    )
    items = [document_to_pharmacy(doc) async for doc in cursor]
    return PaginatedResponse(items=items, page=page, page_size=page_size, total=total)


@router.get("/nearby", response_model=list[NearbyPharmacyResponse])
@limiter.limit(get_settings().api_rate_limit)
async def nearby_pharmacies(
    request: Request,
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> list[NearbyPharmacyResponse]:
    _ = claims
    repository = PharmacyRepository(db)
    docs = await repository.nearby(latitude, longitude, radius_km, page, page_size)
    response = []
    for doc in docs:
        pharmacy = document_to_pharmacy(doc)
        response.append(
            NearbyPharmacyResponse(
                **pharmacy.model_dump(),
                distance_km=round(float(doc.get("distance_meters", 0)) / 1000, 3),
            )
        )
    return response
