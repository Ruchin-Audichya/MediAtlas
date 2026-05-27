from datetime import UTC, datetime
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import UpdateOne

from shared.models.enums import AvailabilityStatus
from shared.schemas.inventory import InventoryItem, StockAlert
from shared.intelligence.medicine_registry import medicine_lookup_key


def inventory_to_document(item: InventoryItem) -> dict[str, Any]:
    doc = item.model_dump(mode="json")
    doc["medicine_name_normalized"] = medicine_lookup_key(item.medicine_name)
    doc["_id"] = f"{item.pharmacy_id}:{doc['medicine_name_normalized']}"
    return doc


class InventoryRepository:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.collection = db.inventory
        self.alerts = db.stock_alerts

    async def bulk_upsert(self, items: list[InventoryItem], batch_size: int = 1000) -> int:
        total = 0
        for offset in range(0, len(items), batch_size):
            batch = items[offset : offset + batch_size]
            operations = []
            for item in batch:
                doc = inventory_to_document(item)
                operations.append(UpdateOne({"_id": doc["_id"]}, {"$set": doc}, upsert=True))
            if operations:
                await self.collection.bulk_write(operations, ordered=False)
                total += len(operations)
        return total

    async def search(
        self,
        medicine: str | None,
        pharmacy_id: str | None = None,
        pharmacy_ids: list[str] | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> list[dict[str, Any]]:
        query = self.search_query(medicine=medicine, pharmacy_id=pharmacy_id, pharmacy_ids=pharmacy_ids)
        cursor = (
            self.collection.find(query)
            .sort([("stock", -1), ("demand_score", -1)])
            .skip((page - 1) * page_size)
            .limit(page_size)
        )
        return [doc async for doc in cursor]

    def search_query(
        self,
        medicine: str | None,
        pharmacy_id: str | None = None,
        pharmacy_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {}
        if medicine:
            query["medicine_name_normalized"] = medicine_lookup_key(medicine)
        if pharmacy_id:
            query["pharmacy_id"] = pharmacy_id
        elif pharmacy_ids is not None:
            query["pharmacy_id"] = {"$in": pharmacy_ids}
        return query

    async def inventory_for_pharmacies(self, medicine: str, pharmacy_ids: list[str]) -> list[dict[str, Any]]:
        cursor = self.collection.find(
            {
                "medicine_name_normalized": medicine_lookup_key(medicine),
                "pharmacy_id": {"$in": pharmacy_ids},
            }
        )
        return [doc async for doc in cursor]

    async def update_stock(
        self,
        pharmacy_id: str,
        medicine_name: str,
        stock_delta: int,
    ) -> tuple[int, int] | None:
        key = f"{pharmacy_id}:{medicine_lookup_key(medicine_name)}"
        doc = await self.collection.find_one({"_id": key})
        if doc is None:
            return None
        old_stock = int(doc["stock"])
        new_stock = max(0, old_stock + stock_delta)
        status = AvailabilityStatus.IN_STOCK
        if new_stock == 0:
            status = AvailabilityStatus.OUT_OF_STOCK
        elif new_stock <= 15:
            status = AvailabilityStatus.LOW_STOCK
        await self.collection.update_one(
            {"_id": key},
            {
                "$set": {
                    "stock": new_stock,
                    "availability_status": status.value,
                    "last_updated": datetime.now(UTC),
                }
            },
        )
        return old_stock, new_stock

    async def insert_alert(self, alert: StockAlert) -> None:
        await self.alerts.insert_one(alert.model_dump(mode="json"))

    async def stock_alerts(self, page: int = 1, page_size: int = 50) -> list[dict[str, Any]]:
        cursor = (
            self.alerts.find({})
            .sort("created_at", -1)
            .skip((page - 1) * page_size)
            .limit(page_size)
        )
        return [doc async for doc in cursor]
