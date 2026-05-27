from datetime import date, datetime

from pydantic import BaseModel, Field

from shared.models.enums import AvailabilityStatus


class InventoryItem(BaseModel):
    medicine_id: str
    medicine_name: str
    pharmacy_id: str
    stock: int = Field(ge=0)
    price: float = Field(gt=0)
    expiry: date
    last_updated: datetime
    demand_score: float = Field(ge=0, le=1)
    batch_number: str
    manufacturer: str
    availability_status: AvailabilityStatus


class InventoryQuery(BaseModel):
    medicine: str | None = None
    pharmacy_id: str | None = None
    city: str | None = None
    availability_status: AvailabilityStatus | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    radius_km: float | None = Field(default=None, gt=0, le=50)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=200)


class InventoryPharmacySummary(BaseModel):
    id: str
    name: str
    city: str
    latitude: float
    longitude: float
    rating: float
    delivery_available: bool
    pharmacy_type: str


class InventoryIntelligenceItem(BaseModel):
    medicine_id: str
    medicine_name: str
    canonical_medicine: str
    generic: str
    brand: str
    category: str
    manufacturer: str
    stock: int = Field(ge=0)
    stock_status: AvailabilityStatus
    pharmacy_id: str
    pharmacy: InventoryPharmacySummary | None = None
    distance_km: float | None = None
    price: float = Field(gt=0)
    availability_confidence: float = Field(ge=0, le=1)
    forecast_risk: float = Field(ge=0, le=1)
    forecast: str
    substitutes: list[str]
    inventory_trend: str
    expiry: date
    last_updated: datetime
    batch_number: str


class StockAlert(BaseModel):
    medicine_name: str
    pharmacy_id: str
    city: str
    current_stock: int
    threshold: int
    shortage_probability: float = Field(ge=0, le=1)
    created_at: datetime
