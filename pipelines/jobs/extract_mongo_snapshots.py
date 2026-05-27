from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from shared.db.mongo import mongo_manager
from shared.db.postgres import postgres_manager


PHARMACY_INSERT = text(
    """
    INSERT INTO raw.pharmacy_snapshot (
        pharmacy_id, name, city, latitude, longitude, rating, delivery_available,
        open_time, close_time, contact, pharmacy_type, delivery_radius
    )
    VALUES (
        :pharmacy_id, :name, :city, :latitude, :longitude, :rating, :delivery_available,
        :open_time, :close_time, :contact, :pharmacy_type, :delivery_radius
    )
    ON CONFLICT (pharmacy_id)
    DO UPDATE SET
        name = EXCLUDED.name,
        city = EXCLUDED.city,
        latitude = EXCLUDED.latitude,
        longitude = EXCLUDED.longitude,
        rating = EXCLUDED.rating,
        delivery_available = EXCLUDED.delivery_available,
        open_time = EXCLUDED.open_time,
        close_time = EXCLUDED.close_time,
        contact = EXCLUDED.contact,
        pharmacy_type = EXCLUDED.pharmacy_type,
        delivery_radius = EXCLUDED.delivery_radius,
        extracted_at = NOW()
    """
)

INVENTORY_INSERT = text(
    """
    INSERT INTO raw.inventory_snapshot (
        inventory_key, medicine_id, medicine_name, pharmacy_id, stock, price, expiry,
        demand_score, batch_number, manufacturer, availability_status
    )
    VALUES (
        :inventory_key, :medicine_id, :medicine_name, :pharmacy_id, :stock, :price, :expiry,
        :demand_score, :batch_number, :manufacturer, :availability_status
    )
    ON CONFLICT (inventory_key)
    DO UPDATE SET
        stock = EXCLUDED.stock,
        price = EXCLUDED.price,
        expiry = EXCLUDED.expiry,
        demand_score = EXCLUDED.demand_score,
        availability_status = EXCLUDED.availability_status,
        extracted_at = NOW()
    """
)


async def extract_snapshots(batch_size: int = 1000) -> dict[str, int]:
    mongo_manager.connect()
    postgres_manager.connect()
    pharmacy_count = await _extract_pharmacies(batch_size)
    inventory_count = await _extract_inventory(batch_size)
    await mongo_manager.close()
    await postgres_manager.close()
    return {"pharmacies": pharmacy_count, "inventory": inventory_count}


async def _extract_pharmacies(batch_size: int) -> int:
    assert postgres_manager.session_factory is not None
    total = 0
    async with postgres_manager.session_factory() as session:
        batch = []
        async for doc in mongo_manager.db.pharmacies.find({}):
            batch.append(
                {
                    "pharmacy_id": str(doc["_id"]),
                    "name": doc["name"],
                    "city": doc["city"],
                    "latitude": doc["latitude"],
                    "longitude": doc["longitude"],
                    "rating": doc["rating"],
                    "delivery_available": doc["delivery_available"],
                    "open_time": doc["open_time"],
                    "close_time": doc["close_time"],
                    "contact": doc["contact"],
                    "pharmacy_type": doc["pharmacy_type"],
                    "delivery_radius": doc["delivery_radius"],
                }
            )
            if len(batch) >= batch_size:
                await session.execute(PHARMACY_INSERT, batch)
                await session.commit()
                total += len(batch)
                batch.clear()
        if batch:
            await session.execute(PHARMACY_INSERT, batch)
            await session.commit()
            total += len(batch)
    return total


async def _extract_inventory(batch_size: int) -> int:
    assert postgres_manager.session_factory is not None
    total = 0
    async with postgres_manager.session_factory() as session:
        batch = []
        async for doc in mongo_manager.db.inventory.find({}):
            batch.append(
                {
                    "inventory_key": str(doc["_id"]),
                    "medicine_id": doc["medicine_id"],
                    "medicine_name": doc["medicine_name"],
                    "pharmacy_id": doc["pharmacy_id"],
                    "stock": doc["stock"],
                    "price": doc["price"],
                    "expiry": doc["expiry"],
                    "demand_score": doc["demand_score"],
                    "batch_number": doc["batch_number"],
                    "manufacturer": doc["manufacturer"],
                    "availability_status": doc["availability_status"],
                }
            )
            if len(batch) >= batch_size:
                await session.execute(INVENTORY_INSERT, batch)
                await session.commit()
                total += len(batch)
                batch.clear()
        if batch:
            await session.execute(INVENTORY_INSERT, batch)
            await session.commit()
            total += len(batch)
    return total


if __name__ == "__main__":
    print(asyncio.run(extract_snapshots()))

