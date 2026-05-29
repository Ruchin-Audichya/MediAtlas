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
from shared.intelligence.ai_context import AIContextAssembler
from shared.intelligence.availability import AvailabilityIntelligenceService
from shared.intelligence.brand_registry import BrandRegistryService
from shared.intelligence.combination_intel import combination_intel
from shared.intelligence.drug_graph import drug_graph
from shared.intelligence.drug_knowledge import drug_knowledge
from shared.intelligence.fact_generator import FactSheet, fact_generator
from shared.intelligence.forecasting import DemandForecaster
from shared.intelligence.inventory_enrichment import InventoryIntelligenceBuilder
from shared.intelligence.medicine_registry import canonical_medicine_name, medicine_registry
from shared.intelligence.patient_safety import patient_safety_service
from shared.intelligence.pharmacy_ranking import pharmacy_ranking_service
from shared.intelligence.substitutes import SubstituteEngine
from shared.intelligence.user_view import build_user_view
from shared.models.enums import EventType, UserRole
from shared.observability.metrics import FAILED_EVENTS
from shared.repositories.inventory_repository import InventoryRepository
from shared.repositories.pharmacy_repository import PharmacyRepository, document_to_pharmacy
from shared.schemas.ai_context import AIContextPacket
from shared.schemas.availability import AvailabilityIntelligenceResponse
from shared.schemas.brand import BrandRecord, BrandResolveResponse
from shared.schemas.combination import CombinationDrugProfile
from shared.schemas.common import PaginatedResponse
from shared.schemas.drug import DrugInfoResponse, InteractionReport
from shared.schemas.forecast import ForecastResponse
from shared.schemas.graph import GraphSubgraph
from shared.schemas.inventory import InventoryIntelligenceItem, StockAlert
from shared.schemas.medicine import MedicineResolveResponse, MedicineSearchResult
from shared.schemas.pharmacy import NearbyPharmacyResponse, Pharmacy
from shared.schemas.pharmacy_ranking import PharmacyRanking
from shared.schemas.safety import PatientSafetySummary
from shared.schemas.substitute import SubstituteResponse
from shared.schemas.user_view import UserCentricView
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


@router.get("/availability", response_model=AvailabilityIntelligenceResponse)
@limiter.limit(get_settings().api_rate_limit)
async def availability(
    request: Request,
    q: str = Query(min_length=1, description="Free-text medicine name, brand, alias, or typo"),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    city: str | None = Query(default=None, description="City for demand forecast context"),
    include_forecast: bool = Query(default=True),
    include_substitutes: bool = Query(default=True),
    limit: int = Query(default=10, ge=1, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> AvailabilityIntelligenceResponse:
    """One-call composed availability intelligence for AI consumers like MediFast.

    Resolves the medicine, then concurrently gathers nearby inventory,
    substitutes, and forecast. Each section degrades independently; the response
    always returns with a machine-readable ``summary`` and per-section status.
    """
    _ = claims
    cache = get_cache()
    cache_key = stable_cache_key(
        "availability",
        q=q,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        city=city,
        include_forecast=include_forecast,
        include_substitutes=include_substitutes,
        limit=limit,
    )

    async def load() -> dict:
        result = await AvailabilityIntelligenceService(db).compose(
            query=q,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            city=city,
            include_forecast=include_forecast,
            include_substitutes=include_substitutes,
            inventory_limit=limit,
        )
        return result.model_dump(mode="json")

    # Short TTL: availability is the freshest signal MediFast relies on.
    return await cache.get_or_set(cache_key, "availability", CacheTTL.AVAILABILITY_SECONDS, load)


@router.get("/ai/context", response_model=AIContextPacket)
@limiter.limit(get_settings().api_rate_limit)
async def ai_context(
    request: Request,
    q: str = Query(min_length=1, description="Free-text medicine name, brand, alias, or typo"),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    city: str | None = Query(default=None, description="City for forecast context"),
    also_taking: str | None = Query(
        default=None,
        description="Comma-separated list of medicines the user already takes (for interaction checks).",
    ),
    include_availability: bool = Query(default=True),
    include_drug: bool = Query(default=True),
    include_interactions: bool = Query(default=True),
    limit: int = Query(default=10, ge=1, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> AIContextPacket:
    """One sophisticated AI context packet for any AI consumer.

    Returns identity, availability, drug knowledge, interactions, a flat
    prompt-ready ``facts`` array, and a ``meta`` block. Each section degrades
    independently so a partial failure still yields a useful packet.
    """
    _ = claims
    request_id = getattr(request.state, "request_id", None)
    other = (
        [item.strip() for item in also_taking.split(",") if item.strip()] if also_taking else []
    )
    cache = get_cache()
    cache_key = stable_cache_key(
        "ai-context",
        q=q,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        city=city,
        also_taking=tuple(sorted(other)),
        include_availability=include_availability,
        include_drug=include_drug,
        include_interactions=include_interactions,
        limit=limit,
    )

    async def load() -> dict:
        packet = await AIContextAssembler(db).assemble(
            query=q,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            city=city,
            also_taking=other,
            include_availability=include_availability,
            include_drug=include_drug,
            include_interactions=include_interactions,
            inventory_limit=limit,
            request_id=request_id,
        )
        return packet.model_dump(mode="json")

    return await cache.get_or_set(cache_key, "ai-context", CacheTTL.AVAILABILITY_SECONDS, load)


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


@router.get("/medicine/brands", response_model=BrandResolveResponse)
@limiter.limit(get_settings().api_rate_limit)
async def medicine_brands(
    request: Request,
    q: str = Query(min_length=1, description="Brand-level free text, e.g. 'Augmentin 625'"),
    limit: int = Query(default=10, ge=1, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> BrandResolveResponse:
    """Search the ingested brand catalog (e.g., the A-Z Indian medicines dataset).

    Returns matching ``BrandRecord`` entries (manufacturer, pack, MRP, parsed
    composition) plus the union of ingredient keys across the matches, so the
    caller can immediately project to monographs and interactions.
    """
    _ = request
    _ = claims
    return await BrandRegistryService(db).search(q, limit=limit)


@router.get("/medicine/brands/by-ingredient", response_model=list[BrandRecord])
@limiter.limit(get_settings().api_rate_limit)
async def brands_by_ingredient(
    request: Request,
    ingredient: str = Query(min_length=2, description="Active ingredient name, e.g. 'Paracetamol'"),
    limit: int = Query(default=25, ge=1, le=200),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> list[BrandRecord]:
    """All ingested brands containing the given active ingredient.

    Useful for "show me everything with Paracetamol" cross-reference queries.
    Returns up to ``limit`` ``BrandRecord`` rows.
    """
    _ = request
    _ = claims
    return await BrandRegistryService(db).by_ingredient(ingredient, limit=limit)


@router.get("/drug/info", response_model=DrugInfoResponse)
@limiter.limit(get_settings().api_rate_limit)
async def drug_info(
    request: Request,
    q: str = Query(min_length=1, description="Medicine name, brand, alias, or active ingredient"),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> DrugInfoResponse:
    """Reference drug monograph: uses, side effects, contraindications, warnings.

    Resolves the query to an active ingredient (decomposing combination drugs)
    and returns merged reference facts plus the molecules it is known to
    interact with. Reference data only; safety reasoning stays with the caller.
    """
    _ = request
    _ = claims
    return drug_knowledge.info(q)


@router.get("/drug/interactions", response_model=InteractionReport)
@limiter.limit(get_settings().api_rate_limit)
async def drug_interactions(
    request: Request,
    medicines: str = Query(
        min_length=1,
        description="Comma-separated medicines, e.g. 'Dolo650,Combiflam,Ecosprin 75'",
    ),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> InteractionReport:
    """Pairwise drug-drug interaction report across a set of medicines.

    Each medicine resolves to its active ingredient(s); interactions are checked
    at the molecule level and graded minor/moderate/major. Reference data only.
    """
    _ = request
    _ = claims
    names = [item.strip() for item in medicines.split(",") if item.strip()]
    return drug_knowledge.interactions_for(names)


@router.get("/drug/safety", response_model=PatientSafetySummary)
@limiter.limit(get_settings().api_rate_limit)
async def drug_safety(
    request: Request,
    q: str = Query(min_length=1, description="Medicine name, brand, alias, or active ingredient"),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> PatientSafetySummary:
    """Patient-safety projection: common vs serious side effects, food/alcohol/
    pregnancy/breastfeeding/elderly/pediatric/driving warnings, drug-drug
    interactions, and conservative safety levels. Reference data only.
    """
    _ = request
    _ = claims
    return patient_safety_service.summarize(q)


@router.get("/drug/combination", response_model=CombinationDrugProfile)
@limiter.limit(get_settings().api_rate_limit)
async def drug_combination(
    request: Request,
    q: str = Query(min_length=1, description="Combination drug name, e.g. 'Combiflam', 'Montek LC'"),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> CombinationDrugProfile:
    """Per-component contribution view of a combination drug.

    Decomposes a multi-ingredient brand into its molecules and shows what each
    contributes (uses, side effects, warnings, contraindications, interactions).
    Single-ingredient medicines return a one-component profile for shape parity.
    """
    _ = request
    _ = claims
    return combination_intel.profile(q)


@router.get("/drug/facts", response_model=FactSheet)
@limiter.limit(get_settings().api_rate_limit)
async def drug_facts(
    request: Request,
    q: str = Query(min_length=1, description="Medicine name, brand, alias, or active ingredient"),
    max_facts: int = Query(default=12, ge=1, le=30),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> FactSheet:
    """LLM-ready fact sheet: short, prompt-droppable statements with sources.

    Each fact is a faithful restatement of monograph content with a category,
    a confidence score, and the source ingredient that grounds it. Designed to
    drop into a RAG ``Reference facts`` section without re-formatting.
    """
    _ = request
    _ = claims
    return fact_generator.generate(q, max_facts=max_facts)


@router.get("/drug/graph", response_model=GraphSubgraph)
@limiter.limit(get_settings().api_rate_limit)
async def drug_graph_endpoint(
    request: Request,
    q: str = Query(min_length=1, description="Medicine name, brand, alias, or active ingredient"),
    depth: int = Query(default=1, ge=1, le=3),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
) -> GraphSubgraph:
    """Bounded knowledge-graph subgraph for a medicine query.

    Returns nodes (medicine, brand, generic, ingredient, side effects, warnings,
    interactions, manufacturer, category, symptoms) and edges with weights.
    Depth=1 returns direct neighbors; depth=2 adds substitutes and interaction
    partners; depth=3 expands further at a (small) cost. Read-only projection
    over the existing world model — no separate graph store.
    """
    _ = request
    _ = claims
    return drug_graph.neighbors_for_medicine(q, depth=depth)


@router.get("/pharmacy/ranking", response_model=PharmacyRanking)
@limiter.limit(get_settings().api_rate_limit)
async def pharmacy_ranking_endpoint(
    request: Request,
    medicine: str = Query(min_length=1),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    limit: int = Query(default=10, ge=1, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> PharmacyRanking:
    """Explainable pharmacy ranking with per-factor score breakdown.

    Reuses the existing inventory enrichment, then layers a transparent
    weighted ranking (stock, distance, forecast, delivery, rating, hours,
    confidence) and produces "Pharmacy A ranked above B because…" pairwise
    explanations.
    """
    _ = claims
    canonical = canonical_medicine_name(medicine)
    pharmacy_ids = None
    if latitude is not None and longitude is not None:
        nearby = await PharmacyRepository(db).nearby(latitude, longitude, radius_km, 1, 1000)
        pharmacy_ids = [str(doc["_id"]) for doc in nearby]
    docs = await InventoryRepository(db).search(
        canonical, None, pharmacy_ids, page=1, page_size=max(limit * 3, limit)
    )
    items = await InventoryIntelligenceBuilder(db).enrich(docs, latitude, longitude)
    return pharmacy_ranking_service.rank(
        items[:limit],
        medicine=canonical,
        max_radius_km=radius_km,
    )


@router.get("/ai/context/user-view", response_model=UserCentricView)
@limiter.limit(get_settings().api_rate_limit)
async def ai_user_view(
    request: Request,
    q: str = Query(min_length=1, description="Free-text medicine name, brand, alias, or typo"),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    city: str | None = Query(default=None),
    also_taking: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> UserCentricView:
    """Compact, render-ready, end-user-centric view.

    Builds the full AI context packet under the hood, then projects it down
    to the small ordered shape a chat UI can render directly: one-liner,
    best pharmacy, alternatives, must-know warnings, common side effects,
    interaction alert, shortage warning, tip, and disclaimer. Designed to
    avoid overwhelming the user with the full structured packet.
    """
    _ = claims
    request_id = getattr(request.state, "request_id", None)
    other = (
        [item.strip() for item in also_taking.split(",") if item.strip()] if also_taking else []
    )
    packet = await AIContextAssembler(db).assemble(
        query=q,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        city=city,
        also_taking=other,
        include_availability=True,
        include_drug=True,
        include_interactions=True,
        inventory_limit=limit,
        request_id=request_id,
    )
    return build_user_view(packet)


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
