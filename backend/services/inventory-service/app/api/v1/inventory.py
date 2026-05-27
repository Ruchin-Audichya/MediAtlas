from fastapi import APIRouter, Depends, Query, Request
from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.core.config import get_settings
from shared.db.mongo import get_mongo_db
from shared.intelligence.inventory_enrichment import InventoryIntelligenceBuilder
from shared.models.enums import UserRole
from shared.repositories.inventory_repository import InventoryRepository
from shared.repositories.pharmacy_repository import PharmacyRepository
from shared.schemas.common import PaginatedResponse
from shared.schemas.inventory import InventoryIntelligenceItem, StockAlert
from shared.security.auth import require_roles
from shared.security.rate_limit import limiter

router = APIRouter(tags=["inventory"])


@router.get("/inventory", response_model=PaginatedResponse[InventoryIntelligenceItem])
@limiter.limit(get_settings().api_rate_limit)
async def get_inventory(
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
    _ = claims
    repository = InventoryRepository(db)
    pharmacy_ids = None
    if latitude is not None and longitude is not None and pharmacy_id is None:
        nearby = await PharmacyRepository(db).nearby(latitude, longitude, radius_km, 1, 1000)
        pharmacy_ids = [str(doc["_id"]) for doc in nearby]
    docs = await repository.search(medicine, pharmacy_id, pharmacy_ids, page, page_size)
    query = repository.search_query(medicine, pharmacy_id, pharmacy_ids)
    total = await db.inventory.count_documents(query)
    return PaginatedResponse(
        items=await InventoryIntelligenceBuilder(db).enrich(docs, latitude, longitude),
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get("/stock-alerts", response_model=list[StockAlert])
@limiter.limit(get_settings().api_rate_limit)
async def get_stock_alerts(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> list[StockAlert]:
    _ = claims
    repository = InventoryRepository(db)
    docs = await repository.stock_alerts(page=page, page_size=page_size)
    return [
        StockAlert(
            medicine_name=doc["medicine_name"],
            pharmacy_id=doc["pharmacy_id"],
            city=doc["city"],
            current_stock=doc["current_stock"],
            threshold=doc["threshold"],
            shortage_probability=doc["shortage_probability"],
            created_at=doc["created_at"],
        )
        for doc in docs
    ]
