from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from integrations.client_sdk import MediAtlasClient
from shared.core.config import get_settings
from shared.db.mongo import mongo_manager
from shared.events.redis_stream import RedisStreamProducer, get_redis
from shared.events.schemas import StreamEvent
from shared.models.enums import EventType
from shared.repositories.inventory_repository import InventoryRepository
from shared.schemas.inventory import StockAlert


DEMO_EMAIL = "demo@mediatlas.local"
DEMO_PASSWORD = "DemoPassword123!"


def authenticate(client: MediAtlasClient) -> None:
    client.register(DEMO_EMAIL, DEMO_PASSWORD, role="Consumer")
    client.login(DEMO_EMAIL, DEMO_PASSWORD)


def scenario_user_search(base_url: str) -> None:
    with MediAtlasClient(base_url) as client:
        authenticate(client)
        resolved = client.resolve_medicine("I need Dolo650")
        inventory = client.get_inventory(medicine="Dolo650", page_size=5)
        forecast = client.get_forecast("Dolo650", "Mumbai")
        substitutes = client.get_substitutes("Dolo650", latitude=19.076, longitude=72.8777)
        nearby = client.get_nearby_pharmacies(19.076, 72.8777, medicine="Dolo650")
        print(
            {
                "scenario": "user_search",
                "resolved": resolved,
                "inventory": inventory,
                "forecast": forecast,
                "substitutes": substitutes,
                "nearby": nearby,
            }
        )


async def scenario_flu_outbreak() -> None:
    settings = get_settings()
    mongo_manager.connect()
    redis = get_redis(settings)
    producer = RedisStreamProducer(redis, settings.redis_stream_inventory)
    now = datetime.now(UTC)
    outbreak = {
        "_id": f"demo_flu_jaipur_{int(now.timestamp())}",
        "type": EventType.DISEASE_OUTBREAK.value,
        "city": "Jaipur",
        "disease": "Flu",
        "severity": 0.81,
        "duration_days": 7,
        "affected_medicines": ["Dolo650", "Crocin", "Paracetamol", "Vitamin C", "Cough Syrup"],
        "starts_at": now,
        "ends_at": now + timedelta(days=7),
        "created_at": now,
    }
    await mongo_manager.db.disease_outbreaks.replace_one({"_id": outbreak["_id"]}, outbreak, upsert=True)
    await producer.publish(
        StreamEvent(
            type=EventType.DISEASE_OUTBREAK,
            aggregate_id=outbreak["_id"],
            producer="demo-flow",
            payload={
                "city": outbreak["city"],
                "disease": outbreak["disease"],
                "severity": outbreak["severity"],
                "duration_days": outbreak["duration_days"],
                "affected_medicines": outbreak["affected_medicines"],
            },
        )
    )
    await mongo_manager.close()
    await redis.aclose()
    print({"scenario": "flu_outbreak", "published": outbreak})


async def scenario_low_stock_recovery() -> None:
    settings = get_settings()
    mongo_manager.connect()
    redis = get_redis(settings)
    producer = RedisStreamProducer(redis, settings.redis_stream_inventory)
    repository = InventoryRepository(mongo_manager.db)
    doc = await mongo_manager.db.inventory.find_one({"medicine_name": "Dolo650"})
    if doc is None:
        raise RuntimeError("Seed inventory before running this scenario.")
    old_stock = int(doc["stock"])
    await mongo_manager.db.inventory.update_one(
        {"_id": doc["_id"]},
        {"$set": {"stock": 5, "availability_status": "low_stock", "last_updated": datetime.now(UTC)}},
    )
    alert = StockAlert(
        medicine_name="Dolo650",
        pharmacy_id=doc["pharmacy_id"],
        city="demo",
        current_stock=5,
        threshold=15,
        shortage_probability=0.92,
        created_at=datetime.now(UTC),
    )
    await repository.insert_alert(alert)
    await producer.publish(
        StreamEvent(
            type=EventType.LOW_STOCK_ALERT,
            aggregate_id=doc["_id"],
            producer="demo-flow",
            payload=alert.model_dump(mode="json"),
        )
    )
    await repository.update_stock(doc["pharmacy_id"], "Dolo650", 120)
    await producer.publish(
        StreamEvent(
            type=EventType.RESTOCK_COMPLETED,
            aggregate_id=f"demo_restock_{doc['_id']}",
            producer="demo-flow",
            payload={
                "medicine": "Dolo650",
                "pharmacy_id": doc["pharmacy_id"],
                "old_stock": 5,
                "new_stock": 125,
                "recovered_from": old_stock,
            },
        )
    )
    await mongo_manager.close()
    await redis.aclose()
    print({"scenario": "low_stock_recovery", "inventory_key": doc["_id"], "new_stock": 125})


def scenario_future_integration(base_url: str) -> None:
    with MediAtlasClient(base_url) as client:
        authenticate(client)
        response = {
            "user_message": "I have fever",
            "mediFast_step_1": "Use its own RAG and memory to understand fever context.",
            "mediFast_step_2": client.search_medicine("fever", limit=3),
            "mediFast_step_3": client.get_nearby_pharmacies(19.076, 72.8777, medicine="Dolo650"),
            "mediFast_step_4": client.get_substitutes("Dolo650", 19.076, 72.8777),
            "mediFast_step_5": client.get_forecast("Dolo650", "Mumbai"),
        }
        print(response)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run MediAtlas demo flows.")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--scenario",
        choices=["user-search", "flu-outbreak", "low-stock-recovery", "future-integration", "all"],
        default="all",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.scenario in {"user-search", "all"}:
        scenario_user_search(args.base_url)
    if args.scenario in {"flu-outbreak", "all"}:
        asyncio.run(scenario_flu_outbreak())
    if args.scenario in {"low-stock-recovery", "all"}:
        asyncio.run(scenario_low_stock_recovery())
    if args.scenario in {"future-integration", "all"}:
        scenario_future_integration(args.base_url)

