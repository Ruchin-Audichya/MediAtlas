import argparse
import asyncio
import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[4]
for path in (SERVICE_ROOT, BACKEND_ROOT):
    if str(path) not in sys.path:
        sys.path.append(str(path))

from app.simulator.inventory_generator import InventoryGenerator
from shared.core.config import get_settings
from shared.db.mongo import mongo_manager
from shared.repositories.inventory_repository import InventoryRepository


async def seed(records: int) -> int:
    settings = get_settings()
    mongo_manager.connect()
    await mongo_manager.ensure_indexes()
    pharmacies = await mongo_manager.db.pharmacies.find(
        {}, {"_id": 1, "pharmacy_type": 1, "city": 1}
    ).to_list(length=None)
    generator = InventoryGenerator(seed=settings.inventory_seed)
    repository = InventoryRepository(mongo_manager.db)
    items = generator.generate_records(pharmacies=pharmacies, records=records)
    inserted = await repository.bulk_upsert(items)
    await mongo_manager.close()
    return inserted


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed synthetic inventory into MongoDB.")
    parser.add_argument("--records", type=int, default=100_000)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    inserted_count = asyncio.run(seed(args.records))
    print(f"seeded_inventory_records={inserted_count}")

