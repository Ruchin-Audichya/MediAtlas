from datetime import time
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReplaceOne

from shared.models.enums import PharmacyType
from shared.schemas.pharmacy import Pharmacy


def pharmacy_to_document(pharmacy: Pharmacy) -> dict[str, Any]:
    doc = pharmacy.model_dump(mode="json")
    doc["_id"] = pharmacy.id
    doc["location"] = {
        "type": "Point",
        "coordinates": [pharmacy.longitude, pharmacy.latitude],
    }
    return doc


def document_to_pharmacy(doc: dict[str, Any]) -> Pharmacy:
    return Pharmacy(
        id=str(doc["_id"]),
        name=doc["name"],
        city=doc["city"],
        latitude=float(doc["latitude"]),
        longitude=float(doc["longitude"]),
        rating=float(doc["rating"]),
        delivery_available=bool(doc["delivery_available"]),
        open_time=time.fromisoformat(doc["open_time"])
        if isinstance(doc["open_time"], str)
        else doc["open_time"],
        close_time=time.fromisoformat(doc["close_time"])
        if isinstance(doc["close_time"], str)
        else doc["close_time"],
        contact=doc["contact"],
        pharmacy_type=PharmacyType(doc["pharmacy_type"]),
        delivery_radius=float(doc["delivery_radius"]),
    )


class PharmacyRepository:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.collection = db.pharmacies

    async def bulk_upsert(self, pharmacies: list[Pharmacy], batch_size: int = 1000) -> int:
        total = 0
        for offset in range(0, len(pharmacies), batch_size):
            batch = pharmacies[offset : offset + batch_size]
            if not batch:
                continue
            docs = [pharmacy_to_document(item) for item in batch]
            await self.collection.bulk_write(
                [ReplaceOne({"_id": doc["_id"]}, doc, upsert=True) for doc in docs],
                ordered=False,
            )
            total += len(docs)
        return total

    async def count(self) -> int:
        return await self.collection.count_documents({})

    async def nearby(
        self,
        latitude: float,
        longitude: float,
        radius_km: float,
        page: int,
        page_size: int,
    ) -> list[dict[str, Any]]:
        cursor = self.collection.aggregate(
            [
                {
                    "$geoNear": {
                        "near": {"type": "Point", "coordinates": [longitude, latitude]},
                        "distanceField": "distance_meters",
                        "maxDistance": radius_km * 1000,
                        "spherical": True,
                    }
                },
                {"$skip": (page - 1) * page_size},
                {"$limit": page_size},
            ]
        )
        return [doc async for doc in cursor]

    async def by_ids(self, ids: list[str]) -> list[dict[str, Any]]:
        cursor = self.collection.find({"_id": {"$in": ids}})
        return [doc async for doc in cursor]
