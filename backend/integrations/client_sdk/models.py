from datetime import datetime
from typing import Any

from pydantic import AnyHttpUrl, BaseModel, Field


class ClientConfig(BaseModel):
    base_url: AnyHttpUrl
    access_token: str | None = None
    timeout_seconds: float = Field(default=4.0, gt=0)
    max_retries: int = Field(default=3, ge=0, le=8)
    backoff_base_seconds: float = Field(default=0.25, gt=0)
    circuit_failure_threshold: int = Field(default=5, ge=1)
    circuit_reset_seconds: float = Field(default=30.0, gt=0)


class UnavailableResponse(BaseModel):
    status: str = "unavailable"
    fallback: bool = True
    endpoint: str
    reason: str
    generated_at: datetime


class NearbyPharmacyQuery(BaseModel):
    latitude: float
    longitude: float
    medicine: str | None = None
    radius_km: float = 5.0
    page: int = 1
    page_size: int = 25


class InventoryQuery(BaseModel):
    medicine: str | None = None
    pharmacy_id: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    radius_km: float = 5.0
    page: int = 1
    page_size: int = 50


class ForecastQuery(BaseModel):
    medicine: str
    city: str
    horizon_days: int = 7


class SubstituteQuery(BaseModel):
    medicine: str
    latitude: float | None = None
    longitude: float | None = None
    radius_km: float = 5.0


class AvailabilityQuery(BaseModel):
    q: str
    latitude: float | None = None
    longitude: float | None = None
    radius_km: float = 5.0
    city: str | None = None
    include_forecast: bool = True
    include_substitutes: bool = True
    limit: int = 10


JsonObject = dict[str, Any]


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str
    role: str
