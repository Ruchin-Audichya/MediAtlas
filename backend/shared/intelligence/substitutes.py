from statistics import median

from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.intelligence.medicine_registry import medicine_registry
from shared.models.medicine import CATALOG_BY_NAME
from shared.repositories.inventory_repository import InventoryRepository
from shared.repositories.pharmacy_repository import PharmacyRepository
from shared.schemas.substitute import SubstituteCandidate, SubstituteResponse


class SubstituteEngine:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.inventory = InventoryRepository(db)
        self.pharmacies = PharmacyRepository(db)

    async def recommend(
        self,
        medicine: str,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float = 5.0,
    ) -> SubstituteResponse:
        resolved = medicine_registry.resolve(medicine)
        if resolved is None:
            return SubstituteResponse(medicine=medicine, substitutes=[])
        source = resolved.profile
        scored: list[SubstituteCandidate] = []
        for candidate_name in medicine_registry.substitutes_for(source.name):
            candidate = CATALOG_BY_NAME[candidate_name.lower()]
            inventory_docs, distance_score = await self._candidate_inventory(
                candidate.name, latitude, longitude, radius_km
            )
            nearby_stock = sum(int(doc["stock"]) for doc in inventory_docs)
            availability_score = min(1.0, nearby_stock / 400) if inventory_docs else 0.0
            median_price = (
                float(median(float(doc["price"]) for doc in inventory_docs))
                if inventory_docs
                else candidate.base_price
            )
            price_score = max(0.0, min(1.0, 1 - (median_price / max(candidate.base_price * 2.5, 1))))
            side_effect_similarity = self._side_effect_similarity(source, candidate)
            score = (
                availability_score * 0.4
                + price_score * 0.2
                + distance_score * 0.2
                + side_effect_similarity * 0.2
            )
            scored.append(
                SubstituteCandidate(
                    medicine_name=candidate.name,
                    active_ingredient=candidate.active_ingredient,
                    score=round(score, 4),
                    availability_score=round(availability_score, 4),
                    price_score=round(price_score, 4),
                    distance_score=round(distance_score, 4),
                    side_effect_similarity=round(side_effect_similarity, 4),
                    median_price=round(median_price, 2),
                    nearby_stock=nearby_stock,
                )
            )
        scored.sort(key=lambda item: item.score, reverse=True)
        return SubstituteResponse(medicine=source.name, substitutes=scored)

    async def _candidate_inventory(
        self,
        medicine: str,
        latitude: float | None,
        longitude: float | None,
        radius_km: float,
    ) -> tuple[list[dict], float]:
        if latitude is None or longitude is None:
            docs = await self.inventory.search(medicine=medicine, page=1, page_size=200)
            return docs, 0.65
        nearby_pharmacies = await self.pharmacies.nearby(latitude, longitude, radius_km, 1, 100)
        pharmacy_ids = [str(doc["_id"]) for doc in nearby_pharmacies]
        docs = await self.inventory.inventory_for_pharmacies(medicine, pharmacy_ids)
        stocked_ids = {doc["pharmacy_id"] for doc in docs if int(doc["stock"]) > 0}
        if not stocked_ids:
            return docs, 0.15 if docs else 0.0
        distance_scores = []
        for pharmacy in nearby_pharmacies:
            if str(pharmacy["_id"]) in stocked_ids:
                distance_km = float(pharmacy.get("distance_meters", radius_km * 1000)) / 1000
                distance_scores.append(max(0.0, 1 - distance_km / radius_km))
        return docs, max(distance_scores) if distance_scores else 0.15

    def _side_effect_similarity(self, source, candidate) -> float:
        source_effects = set(source.side_effect_profile)
        candidate_effects = set(candidate.side_effect_profile)
        if not source_effects and not candidate_effects:
            return 1.0
        union = source_effects | candidate_effects
        return len(source_effects & candidate_effects) / len(union) if union else 1.0
