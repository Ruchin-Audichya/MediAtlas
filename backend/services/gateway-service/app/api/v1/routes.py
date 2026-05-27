import asyncio
import json
import logging
from time import monotonic

from fastapi import APIRouter, Depends, Query, Request
from motor.motor_asyncio import AsyncIOMotorDatabase
from starlette.responses import StreamingResponse

from shared.cache.redis_cache import CacheTTL, get_cache, stable_cache_key
from shared.core.config import get_settings
from shared.db.mongo import get_mongo_db
from shared.events.redis_stream import RedisStreamProducer, get_redis
from shared.events.schemas import StreamEvent
from shared.intelligence.forecasting import DemandForecaster
from shared.intelligence.inventory_enrichment import InventoryIntelligenceBuilder
from shared.intelligence.medicine_registry import canonical_medicine_name, medicine_registry
from shared.intelligence.substitutes import SubstituteEngine
from shared.models.enums import EventType, UserRole
from shared.observability.metrics import FAILED_EVENTS
from shared.repositories.inventory_repository import InventoryRepository
from shared.repositories.pharmacy_repository import PharmacyRepository, document_to_pharmacy
from shared.schemas.common import PaginatedResponse
from shared.schemas.forecast import ForecastResponse
from shared.schemas.inventory import InventoryIntelligenceItem, StockAlert
from shared.schemas.medicine import MedicineResolveResponse, MedicineSearchResult
from shared.schemas.pharmacy import NearbyPharmacyResponse, Pharmacy
from shared.schemas.substitute import SubstituteResponse
from shared.security.auth import require_roles
from shared.security.rate_limit import limiter

router = APIRouter(tags=["gateway"])
logger = logging.getLogger(__name__)


@router.get("/pharmacies/nearby", response_model=list[NearbyPharmacyResponse])
@limiter.limit(get_settings().api_rate_limit)
async def nearby_pharmacies(
    request: Request,
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    medicine: str | None = Query(default=None, min_length=2),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> list[NearbyPharmacyResponse]:
    _ = claims
    cache = get_cache()
    cache_key = stable_cache_key(
        "pharmacies-nearby",
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        medicine=medicine,
        page=page,
        page_size=page_size,
    )

    async def load() -> list[dict]:
        return [
            item.model_dump(mode="json")
            for item in await _nearby_pharmacies_uncached(
                latitude, longitude, radius_km, medicine, page, page_size, db
            )
        ]

    return await cache.get_or_set(cache_key, "pharmacy", CacheTTL.PHARMACY_SECONDS, load)


async def _nearby_pharmacies_uncached(
    latitude: float,
    longitude: float,
    radius_km: float,
    medicine: str | None,
    page: int,
    page_size: int,
    db: AsyncIOMotorDatabase,
) -> list[NearbyPharmacyResponse]:
    pharmacy_repository = PharmacyRepository(db)
    inventory_repository = InventoryRepository(db)
    pharmacy_docs = await pharmacy_repository.nearby(latitude, longitude, radius_km, page, page_size)
    inventory_by_pharmacy = {}
    resolved_medicine = canonical_medicine_name(medicine) if medicine else None
    if resolved_medicine:
        pharmacy_ids = [str(doc["_id"]) for doc in pharmacy_docs]
        inventory_docs = await inventory_repository.inventory_for_pharmacies(resolved_medicine, pharmacy_ids)
        inventory_by_pharmacy = {doc["pharmacy_id"]: doc for doc in inventory_docs}

    response = []
    for doc in pharmacy_docs:
        pharmacy = document_to_pharmacy(doc)
        inventory = inventory_by_pharmacy.get(pharmacy.id)
        response.append(
            NearbyPharmacyResponse(
                **pharmacy.model_dump(),
                distance_km=round(float(doc.get("distance_meters", 0)) / 1000, 3),
                stock=int(inventory["stock"]) if inventory else None,
                availability_status=inventory["availability_status"] if inventory else None,
            )
        )
    return response


@router.get("/pharmacies", response_model=PaginatedResponse[Pharmacy])
@limiter.limit(get_settings().api_rate_limit)
async def pharmacies(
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
    return PaginatedResponse(
        items=[document_to_pharmacy(doc) async for doc in cursor],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get("/inventory", response_model=PaginatedResponse[InventoryIntelligenceItem])
@limiter.limit(get_settings().api_rate_limit)
async def inventory(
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
    cache = get_cache()
    cache_key = stable_cache_key(
        "inventory",
        medicine=medicine,
        pharmacy_id=pharmacy_id,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        page=page,
        page_size=page_size,
    )

    async def load() -> dict:
        return (
            await _inventory_uncached(
                medicine, pharmacy_id, latitude, longitude, radius_km, page, page_size, db
            )
        ).model_dump(mode="json")

    return await cache.get_or_set(cache_key, "inventory", CacheTTL.INVENTORY_SECONDS, load)


async def _inventory_uncached(
    medicine: str | None,
    pharmacy_id: str | None,
    latitude: float | None,
    longitude: float | None,
    radius_km: float,
    page: int,
    page_size: int,
    db: AsyncIOMotorDatabase,
) -> PaginatedResponse[InventoryIntelligenceItem]:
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


@router.get("/forecast", response_model=ForecastResponse)
@limiter.limit(get_settings().api_rate_limit)
async def forecast(
    request: Request,
    medicine: str = Query(min_length=2),
    city: str = Query(min_length=2),
    horizon_days: int = Query(default=7, ge=1, le=30),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> ForecastResponse:
    _ = claims
    cache = get_cache()
    cache_key = stable_cache_key(
        "forecast",
        medicine=medicine,
        city=city,
        horizon_days=horizon_days,
    )

    async def load() -> dict:
        result = await DemandForecaster(db).predict(medicine, city, horizon_days)
        try:
            await RedisStreamProducer(get_redis(), get_settings().redis_stream_inventory).publish(
                StreamEvent(
                    type=EventType.FORECAST_UPDATED,
                    aggregate_id=f"{city}:{medicine}",
                    producer="gateway-service",
                    payload=result.model_dump(mode="json"),
                )
            )
        except Exception:
            FAILED_EVENTS.labels("gateway-service", EventType.FORECAST_UPDATED.value).inc()
            logger.exception("forecast_event_publish_failed", extra={"city": city, "medicine": medicine})
        return result.model_dump(mode="json")

    return await cache.get_or_set(cache_key, "forecast", CacheTTL.FORECAST_SECONDS, load)


@router.get("/substitute", response_model=SubstituteResponse)
@limiter.limit(get_settings().api_rate_limit)
async def substitute(
    request: Request,
    medicine: str = Query(min_length=2),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> SubstituteResponse:
    _ = claims
    cache = get_cache()
    cache_key = stable_cache_key(
        "substitute",
        medicine=medicine,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
    )

    async def load() -> dict:
        return (
            await SubstituteEngine(db).recommend(medicine, latitude, longitude, radius_km)
        ).model_dump(mode="json")

    return await cache.get_or_set(cache_key, "substitute", CacheTTL.SUBSTITUTE_SECONDS, load)


@router.get("/medicine/search", response_model=list[MedicineSearchResult])
@limiter.limit(get_settings().api_rate_limit)
async def medicine_search(
    request: Request,
    q: str = Query(min_length=1),
    limit: int = Query(default=10, ge=1, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> list[MedicineSearchResult]:
    _ = claims
    return medicine_registry.search(q, limit=limit)


@router.get("/medicine/resolve", response_model=MedicineResolveResponse)
@limiter.limit(get_settings().api_rate_limit)
async def medicine_resolve(
    request: Request,
    q: str = Query(min_length=1),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> MedicineResolveResponse:
    _ = request
    _ = claims
    return medicine_registry.resolve_response(q)


@router.get("/stock-alerts", response_model=list[StockAlert])
@limiter.limit(get_settings().api_rate_limit)
async def stock_alerts(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> list[StockAlert]:
    _ = claims
    docs = await InventoryRepository(db).stock_alerts(page, page_size)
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


@router.get("/events/stream")
@limiter.limit(get_settings().api_rate_limit)
async def event_stream(
    request: Request,
    types: str | None = Query(default=None, description="Comma-separated event types"),
    timeout_seconds: int = Query(default=300, ge=5, le=3600),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> StreamingResponse:
    _ = claims
    requested_types = {item.strip() for item in types.split(",") if item.strip()} if types else set()

    async def stream():
        redis = get_redis()
        stream_name = get_settings().redis_stream_inventory
        last_id = "$"
        deadline = monotonic() + timeout_seconds
        yield "event: ready\ndata: {\"status\":\"subscribed\"}\n\n"
        while monotonic() < deadline:
            if await request.is_disconnected():
                break
            messages = await redis.xread({stream_name: last_id}, count=25, block=5000)
            if not messages:
                yield "event: heartbeat\ndata: {}\n\n"
                await asyncio.sleep(0)
                continue
            for _, entries in messages:
                for message_id, fields in entries:
                    last_id = message_id
                    raw = fields.get(b"event") or fields.get("event")
                    event = StreamEvent.model_validate_json(raw)
                    if requested_types and event.type.value not in requested_types:
                        continue
                    payload = event.model_dump(mode="json")
                    yield f"event: {event.type.value}\ndata: {json.dumps(payload, default=str)}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
