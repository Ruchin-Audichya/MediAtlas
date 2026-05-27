from enum import StrEnum


class PharmacyType(StrEnum):
    RETAIL = "retail"
    CHAIN = "chain"
    HOSPITAL = "hospital"
    WHOLESALE = "wholesale"
    ECOM_PARTNER = "ecom_partner"


class AvailabilityStatus(StrEnum):
    IN_STOCK = "in_stock"
    LOW_STOCK = "low_stock"
    OUT_OF_STOCK = "out_of_stock"
    RESTOCKING = "restocking"


class EventType(StrEnum):
    STOCK_UPDATED = "StockUpdated"
    LOW_STOCK_ALERT = "LowStockAlert"
    RESTOCK_CREATED = "RestockCreated"
    RESTOCK_COMPLETED = "RestockCompleted"
    DEMAND_SPIKE_DETECTED = "DemandSpikeDetected"
    DISEASE_OUTBREAK = "DiseaseOutbreak"
    FORECAST_UPDATED = "ForecastUpdated"
    PHARMACY_OPENED = "PharmacyOpened"
    PHARMACY_CLOSED = "PharmacyClosed"


class UserRole(StrEnum):
    ADMIN = "Admin"
    PHARMACY = "Pharmacy"
    CONSUMER = "Consumer"
