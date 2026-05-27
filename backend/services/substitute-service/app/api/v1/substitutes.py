from fastapi import APIRouter, Depends, Query, Request
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.engine.medicine_graph import SubstituteEngine
from shared.core.config import get_settings
from shared.db.mongo import get_mongo_db
from shared.models.enums import UserRole
from shared.schemas.substitute import SubstituteResponse
from shared.security.auth import require_roles
from shared.security.rate_limit import limiter

router = APIRouter(prefix="/substitute", tags=["substitute"])


@router.get("", response_model=SubstituteResponse)
@limiter.limit(get_settings().api_rate_limit)
async def get_substitutes(
    request: Request,
    medicine: str = Query(min_length=2),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=5.0, gt=0, le=50),
    claims: dict = Depends(require_roles(UserRole.ADMIN, UserRole.PHARMACY, UserRole.CONSUMER)),
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> SubstituteResponse:
    _ = claims
    engine = SubstituteEngine(db)
    return await engine.recommend(medicine, latitude, longitude, radius_km)
