import asyncio
import logging
from datetime import UTC, datetime

from shared.core.config import get_settings
from shared.events.redis_stream import RedisStreamProducer, get_redis
from shared.events.schemas import StreamEvent
from shared.models.enums import EventType
from shared.observability.metrics import INVENTORY_UPDATES
from shared.repositories.inventory_repository import InventoryRepository
from shared.schemas.inventory import StockAlert
from shared.db.mongo import mongo_manager

from app.simulator.catalog import CATALOG_BY_NAME
from app.simulator.outbreaks import DiseaseOutbreakEngine
from app.simulator.restocking import RestockPlanner
from app.simulator.rules import SimulationRuleEngine

logger = logging.getLogger(__name__)


class InventorySimulationRunner:
    def __init__(self, interval_seconds: int = 30, sample_size: int = 500) -> None:
        self.settings = get_settings()
        self.interval_seconds = interval_seconds
        self.sample_size = sample_size
        self.rules = SimulationRuleEngine(seed=self.settings.inventory_seed)

    async def run_forever(self) -> None:
        mongo_manager.connect()
        await mongo_manager.ensure_indexes()
        redis = get_redis(self.settings)
        producer = RedisStreamProducer(redis, self.settings.redis_stream_inventory)
        repository = InventoryRepository(mongo_manager.db)
        outbreak_engine = DiseaseOutbreakEngine(mongo_manager.db, producer, self.settings.inventory_seed)
        restock_planner = RestockPlanner(
            mongo_manager.db,
            repository,
            producer,
            self.rules,
            self.settings.inventory_seed,
        )
        while True:
            await self._tick(repository, producer, outbreak_engine, restock_planner)
            await asyncio.sleep(self.interval_seconds)

    async def _tick(
        self,
        repository: InventoryRepository,
        producer: RedisStreamProducer,
        outbreak_engine: DiseaseOutbreakEngine,
        restock_planner: RestockPlanner,
    ) -> None:
        await restock_planner.complete_due_restocks()
        await outbreak_engine.maybe_start_outbreak()
        cursor = mongo_manager.db.inventory.aggregate([{"$sample": {"size": self.sample_size}}])
        async for doc in cursor:
            profile = CATALOG_BY_NAME.get(doc["medicine_name"].lower())
            if profile is None:
                continue
            city = await self._city_for_pharmacy(doc["pharmacy_id"])
            outbreak_severity = await outbreak_engine.active_severity(city, doc["medicine_name"])
            scenario = self.rules.scenario_for(
                profile,
                current_time=datetime.now(),
                outbreak_severity=outbreak_severity,
            )
            old_stock = int(doc["stock"])
            decrement = self.rules.stock_decrement(old_stock, profile, scenario)
            await restock_planner.maybe_create_restock(doc, profile, scenario, old_stock - decrement)

            result = await repository.update_stock(doc["pharmacy_id"], doc["medicine_name"], -decrement)
            if result is None:
                continue
            old_value, new_value = result
            await producer.publish(
                StreamEvent(
                    type=EventType.STOCK_UPDATED,
                    aggregate_id=doc["_id"],
                    producer="inventory-service",
                    payload={
                        "medicine": doc["medicine_name"],
                        "pharmacy_id": doc["pharmacy_id"],
                        "old_stock": old_value,
                        "new_stock": new_value,
                        "scenario": scenario.name,
                        "city": city,
                        "outbreak_severity": outbreak_severity,
                    },
                )
            )
            INVENTORY_UPDATES.labels(city, doc["medicine_name"], "stock_decrement").inc()
            if scenario.name != "baseline":
                await producer.publish(
                    StreamEvent(
                        type=EventType.DEMAND_SPIKE_DETECTED,
                        aggregate_id=doc["_id"],
                        producer="inventory-service",
                        payload={
                            "medicine": doc["medicine_name"],
                            "pharmacy_id": doc["pharmacy_id"],
                            "city": city,
                            "scenario": scenario.name,
                            "demand_score_delta": scenario.demand_score_delta,
                        },
                    )
                )
            if new_value <= 15:
                await repository.insert_alert(
                    StockAlert(
                        medicine_name=doc["medicine_name"],
                        pharmacy_id=doc["pharmacy_id"],
                        city=city,
                        current_stock=new_value,
                        threshold=15,
                        shortage_probability=self._shortage_probability(new_value, doc["demand_score"]),
                        created_at=datetime.now(UTC),
                    )
                )
                await producer.publish(
                    StreamEvent(
                        type=EventType.LOW_STOCK_ALERT,
                        aggregate_id=doc["_id"],
                        producer="inventory-service",
                        payload={
                            "medicine": doc["medicine_name"],
                            "pharmacy_id": doc["pharmacy_id"],
                            "current_stock": new_value,
                            "threshold": 15,
                        },
                    )
                )

    def _shortage_probability(self, stock: int, demand_score: float) -> float:
        pressure = (1 - min(stock, 15) / 15) * 0.65 + float(demand_score) * 0.35
        return round(max(0.0, min(1.0, pressure)), 4)

    async def _city_for_pharmacy(self, pharmacy_id: str) -> str:
        pharmacy = await mongo_manager.db.pharmacies.find_one({"_id": pharmacy_id}, {"city": 1})
        return str(pharmacy.get("city", "unknown")) if pharmacy else "unknown"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(InventorySimulationRunner().run_forever())
