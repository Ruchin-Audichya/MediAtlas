import argparse
import asyncio
import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[4]
for path in (SERVICE_ROOT, BACKEND_ROOT):
    if str(path) not in sys.path:
        sys.path.append(str(path))

from app.generators.pharmacy_generator import PharmacyGenerator
from shared.core.config import get_settings
from shared.db.mongo import mongo_manager
from shared.repositories.pharmacy_repository import PharmacyRepository


async def seed(count: int) -> int:
    settings = get_settings()
    mongo_manager.connect()
    await mongo_manager.ensure_indexes()
    generator = PharmacyGenerator(seed=settings.pharmacy_seed)
    repository = PharmacyRepository(mongo_manager.db)
    pharmacies = generator.generate_many(count)
    inserted = await repository.bulk_upsert(pharmacies)
    await mongo_manager.close()
    return inserted


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed synthetic pharmacies into MongoDB.")
    parser.add_argument("--count", type=int, default=10_000)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    inserted_count = asyncio.run(seed(args.count))
    print(f"seeded_pharmacies={inserted_count}")
