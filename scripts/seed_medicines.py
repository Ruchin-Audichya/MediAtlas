import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from pymongo import ReplaceOne

from shared.db.mongo import mongo_manager
from shared.intelligence.medicine_registry import medicine_registry
from shared.models.medicine import MEDICINE_CATALOG


async def seed_medicines() -> int:
    mongo_manager.connect()
    await mongo_manager.ensure_indexes()
    operations = []
    for profile in MEDICINE_CATALOG:
        result = medicine_registry.resolve_response(profile.name)
        doc = {
            "_id": profile.medicine_id,
            "medicine_name": profile.name,
            "active_ingredient": profile.active_ingredient,
            "category": profile.category,
            "base_price": profile.base_price,
            "demand_weight": profile.demand_weight,
            "manufacturers": list(profile.manufacturers),
            "aliases": result.matches[0].aliases if result.matches else [],
            "brands": result.matches[0].brands if result.matches else [profile.name],
            "symptoms": result.matches[0].symptoms if result.matches else [],
        }
        operations.append(
            ReplaceOne({"_id": profile.medicine_id}, doc, upsert=True)
        )
    if operations:
        await mongo_manager.db.medicines.bulk_write(operations, ordered=False)
    await mongo_manager.close()
    return len(operations)


if __name__ == "__main__":
    print(f"seeded_medicines={asyncio.run(seed_medicines())}")
