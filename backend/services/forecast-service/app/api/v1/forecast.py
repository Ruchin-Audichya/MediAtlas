from fastapi import APIRouter, Depends, Query, Request
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.ml.inference import DemandForecaster
from shared.core.config import get_settings
from shared.db.mongo import get_mongo_db
from shared.models.enums import UserRole
from shared.schemas.forecast import ForecastResponse
from shared.security.auth import require_roles
from shared.security.rate_limit import limiter

router = APIRouter(prefix="/forecast", tags=["forecast"])


@router.get("", response_model=ForecastResponse)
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
    forecaster = DemandForecaster(db)
    return await forecaster.predict(medicine=medicine, city=city, horizon_days=horizon_days)
