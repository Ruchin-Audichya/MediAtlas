from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from random import Random

from shared.models.enums import AvailabilityStatus, PharmacyType
from shared.schemas.inventory import InventoryItem

from app.simulator.catalog import MEDICINE_CATALOG, MedicineProfile


class InventoryGenerator:
    def __init__(self, seed: int) -> None:
        self.random = Random(seed)

    def generate_records(self, pharmacies: list[dict], records: int) -> list[InventoryItem]:
        if not pharmacies:
            raise ValueError("pharmacy seed data is required before inventory generation")
        generated: list[InventoryItem] = []
        pharmacy_count = len(pharmacies)
        for index in range(records):
            pharmacy = pharmacies[index % pharmacy_count]
            profile = self._medicine_for_pharmacy(index, pharmacy)
            generated.append(self._inventory_item(profile, pharmacy))
        return generated

    def _medicine_for_pharmacy(self, index: int, pharmacy: dict) -> MedicineProfile:
        offset = index // max(1, len(MEDICINE_CATALOG))
        catalog_index = (index + offset + self._type_offset(pharmacy["pharmacy_type"])) % len(
            MEDICINE_CATALOG
        )
        return MEDICINE_CATALOG[catalog_index]

    def _inventory_item(self, profile: MedicineProfile, pharmacy: dict) -> InventoryItem:
        stock = self._stock_level(profile, pharmacy["pharmacy_type"])
        demand_score = min(1.0, max(0.0, self.random.gauss(profile.demand_weight, 0.12)))
        price_multiplier = self.random.uniform(0.88, 1.22)
        price = round(profile.base_price * price_multiplier, 2)
        expiry = date.today() + timedelta(days=self.random.randint(45, 900))
        return InventoryItem(
            medicine_id=profile.medicine_id,
            medicine_name=profile.name,
            pharmacy_id=str(pharmacy["_id"]),
            stock=stock,
            price=price,
            expiry=expiry,
            last_updated=datetime.now(UTC),
            demand_score=round(demand_score, 4),
            batch_number=self._batch_number(profile),
            manufacturer=self.random.choice(profile.manufacturers),
            availability_status=self._availability(stock),
        )

    def _stock_level(self, profile: MedicineProfile, pharmacy_type: str) -> int:
        base = {
            PharmacyType.RETAIL.value: 55,
            PharmacyType.CHAIN.value: 95,
            PharmacyType.HOSPITAL.value: 130,
            PharmacyType.WHOLESALE.value: 220,
            PharmacyType.ECOM_PARTNER.value: 160,
        }.get(pharmacy_type, 60)
        demand_multiplier = 0.5 + profile.demand_weight
        return max(0, int(self.random.gauss(base * demand_multiplier, base * 0.25)))

    def _availability(self, stock: int) -> AvailabilityStatus:
        if stock == 0:
            return AvailabilityStatus.OUT_OF_STOCK
        if stock <= 15:
            return AvailabilityStatus.LOW_STOCK
        return AvailabilityStatus.IN_STOCK

    def _batch_number(self, profile: MedicineProfile) -> str:
        suffix = "".join(self.random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
        return f"{profile.medicine_id.upper()}-{suffix}"

    def _type_offset(self, pharmacy_type: str) -> int:
        return {
            PharmacyType.RETAIL.value: 0,
            PharmacyType.CHAIN.value: 2,
            PharmacyType.HOSPITAL.value: 5,
            PharmacyType.WHOLESALE.value: 8,
            PharmacyType.ECOM_PARTNER.value: 11,
        }.get(pharmacy_type, 0)

