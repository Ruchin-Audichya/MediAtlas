from typing import TypedDict


class UnavailableContract(TypedDict):
    status: str
    fallback: bool
    endpoint: str
    reason: str
    generated_at: str


class NearbyPharmacyContract(TypedDict, total=False):
    id: str
    name: str
    city: str
    latitude: float
    longitude: float
    rating: float
    delivery_available: bool
    pharmacy_type: str
    distance_km: float
    stock: int
    availability_status: str


class InventoryPharmacyContract(TypedDict, total=False):
    id: str
    name: str
    city: str
    latitude: float
    longitude: float
    rating: float
    delivery_available: bool
    pharmacy_type: str


class InventoryIntelligenceContract(TypedDict, total=False):
    medicine_id: str
    medicine_name: str
    canonical_medicine: str
    generic: str
    brand: str
    category: str
    manufacturer: str
    stock: int
    stock_status: str
    pharmacy_id: str
    pharmacy: InventoryPharmacyContract
    distance_km: float
    price: float
    availability_confidence: float
    forecast_risk: float
    forecast: str
    substitutes: list[str]
    inventory_trend: str


class StreamEventContract(TypedDict, total=False):
    event_id: str
    type: str
    aggregate_id: str
    occurred_at: str
    producer: str
    payload: dict
    schema_version: int
    attempt: int
