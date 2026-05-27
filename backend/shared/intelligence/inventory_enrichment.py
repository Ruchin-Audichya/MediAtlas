from __future__ import annotations

from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.intelligence.medicine_registry import medicine_registry
from shared.repositories.pharmacy_repository import PharmacyRepository
from shared.schemas.inventory import InventoryIntelligenceItem, InventoryPharmacySummary
from shared.utils.geo import haversine_km


class InventoryIntelligenceBuilder:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.db = db
        self.pharmacies = PharmacyRepository(db)

    async def enrich(
        self,
        inventory_docs: list[dict[str, Any]],
        latitude: float | None = None,
        longitude: float | None = None,
    ) -> list[InventoryIntelligenceItem]:
        pharmacy_ids = sorted({str(doc["pharmacy_id"]) for doc in inventory_docs})
        pharmacy_docs = await self.pharmacies.by_ids(pharmacy_ids) if pharmacy_ids else []
        pharmacies = {str(doc["_id"]): doc for doc in pharmacy_docs}
        return [
            self._enrich_doc(doc, pharmacies.get(str(doc["pharmacy_id"])), latitude, longitude)
            for doc in inventory_docs
        ]

    def _enrich_doc(
        self,
        doc: dict[str, Any],
        pharmacy_doc: dict[str, Any] | None,
        latitude: float | None,
        longitude: float | None,
    ) -> InventoryIntelligenceItem:
        resolved = medicine_registry.resolve(str(doc["medicine_name"]))
        profile = resolved.profile if resolved else None
        canonical = profile.name if profile else str(doc["medicine_name"])
        generic = profile.active_ingredient if profile else canonical
        category = profile.category if profile else "unknown"
        stock = int(doc["stock"])
        demand_score = float(doc.get("demand_score", 0.5))
        forecast_risk = self._forecast_risk(stock=stock, demand_score=demand_score)
        pharmacy = self._pharmacy_summary(pharmacy_doc)
        distance = self._distance(latitude, longitude, pharmacy_doc)
        return InventoryIntelligenceItem(
            medicine_id=str(doc["medicine_id"]),
            medicine_name=str(doc["medicine_name"]),
            canonical_medicine=canonical,
            generic=generic,
            brand=canonical,
            category=category,
            manufacturer=str(doc["manufacturer"]),
            stock=stock,
            stock_status=doc["availability_status"],
            pharmacy_id=str(doc["pharmacy_id"]),
            pharmacy=pharmacy,
            distance_km=distance,
            price=float(doc["price"]),
            availability_confidence=self._availability_confidence(stock, demand_score),
            forecast_risk=forecast_risk,
            forecast=self._forecast_summary(forecast_risk),
            substitutes=medicine_registry.substitutes_for(canonical),
            inventory_trend=self._inventory_trend(stock, demand_score, forecast_risk),
            expiry=doc["expiry"],
            last_updated=doc["last_updated"],
            batch_number=str(doc["batch_number"]),
        )

    def _pharmacy_summary(self, doc: dict[str, Any] | None) -> InventoryPharmacySummary | None:
        if doc is None:
            return None
        return InventoryPharmacySummary(
            id=str(doc["_id"]),
            name=str(doc["name"]),
            city=str(doc["city"]),
            latitude=float(doc["latitude"]),
            longitude=float(doc["longitude"]),
            rating=float(doc["rating"]),
            delivery_available=bool(doc["delivery_available"]),
            pharmacy_type=str(doc["pharmacy_type"]),
        )

    def _distance(
        self,
        latitude: float | None,
        longitude: float | None,
        pharmacy_doc: dict[str, Any] | None,
    ) -> float | None:
        if latitude is None or longitude is None or pharmacy_doc is None:
            return None
        return round(
            haversine_km(
                latitude,
                longitude,
                float(pharmacy_doc["latitude"]),
                float(pharmacy_doc["longitude"]),
            ),
            3,
        )

    def _availability_confidence(self, stock: int, demand_score: float) -> float:
        if stock <= 0:
            return 0.03
        stock_signal = min(1.0, stock / 80)
        demand_penalty = min(0.35, demand_score * 0.22)
        return round(max(0.05, min(0.99, 0.25 + stock_signal * 0.72 - demand_penalty)), 4)

    def _forecast_risk(self, stock: int, demand_score: float) -> float:
        stock_pressure = max(0.0, 1 - stock / 60)
        return round(min(1.0, stock_pressure * 0.70 + demand_score * 0.35), 4)

    def _forecast_summary(self, risk: float) -> str:
        if risk >= 0.75:
            return "High demand tomorrow; shortage risk elevated"
        if risk >= 0.45:
            return "Moderate demand expected; monitor stock"
        return "Demand stable over the next day"

    def _inventory_trend(self, stock: int, demand_score: float, forecast_risk: float) -> str:
        if stock <= 0:
            return "out_of_stock"
        if stock <= 15 or forecast_risk >= 0.75:
            return "restock_needed"
        if demand_score >= 0.70:
            return "rising_demand"
        return "stable"
