from datetime import time

from pydantic import BaseModel, Field

from shared.models.enums import PharmacyType
from shared.schemas.common import Location


class Pharmacy(BaseModel):
    id: str
    name: str
    city: str
    latitude: float
    longitude: float
    rating: float = Field(ge=1, le=5)
    delivery_available: bool
    open_time: time
    close_time: time
    contact: str
    pharmacy_type: PharmacyType
    delivery_radius: float = Field(ge=0)


class PharmacyCreate(Pharmacy):
    """Input schema for generated or externally registered pharmacies."""


class NearbyPharmacyRequest(Location):
    medicine: str | None = None
    radius_km: float = Field(default=5.0, gt=0, le=50)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)


class NearbyPharmacyResponse(Pharmacy):
    distance_km: float
    stock: int | None = None
    availability_status: str | None = None
