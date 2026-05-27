from datetime import UTC, datetime, timedelta
from random import Random

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.simulator.catalog import MedicineProfile
from app.simulator.rules import DemandScenario, SimulationRuleEngine
from shared.events.redis_stream import RedisStreamProducer
from shared.events.schemas import StreamEvent
from shared.models.enums import EventType
from shared.repositories.inventory_repository import InventoryRepository


SUPPLIERS = ("Apollo Supply", "MedPlus Wholesale", "Cipla Direct", "Metro Pharma Logistics")


class RestockPlanner:
    def __init__(
        self,
        db: AsyncIOMotorDatabase,
        repository: InventoryRepository,
        producer: RedisStreamProducer,
        rule_engine: SimulationRuleEngine,
        seed: int,
    ) -> None:
        self.db = db
        self.repository = repository
        self.producer = producer
        self.rule_engine = rule_engine
        self.random = Random(seed + 202)

    async def complete_due_restocks(self) -> int:
        now = datetime.now(UTC)
        cursor = self.db.restock_orders.find({"status": "created", "expected_arrival": {"$lte": now}})
        completed = 0
        async for order in cursor:
            result = await self.repository.update_stock(
                order["pharmacy_id"],
                order["medicine_name"],
                int(order["quantity"]),
            )
            await self.db.restock_orders.update_one(
                {"_id": order["_id"]},
                {"$set": {"status": "completed", "completed_at": now}},
            )
            if result is None:
                continue
            old_stock, new_stock = result
            await self.producer.publish(
                StreamEvent(
                    type=EventType.RESTOCK_COMPLETED,
                    aggregate_id=order["_id"],
                    producer="inventory-service",
                    payload={
                        "medicine": order["medicine_name"],
                        "pharmacy_id": order["pharmacy_id"],
                        "supplier": order["supplier"],
                        "quantity": order["quantity"],
                        "old_stock": old_stock,
                        "new_stock": new_stock,
                    },
                )
            )
            completed += 1
        return completed

    async def maybe_create_restock(
        self,
        inventory_doc: dict,
        profile: MedicineProfile,
        scenario: DemandScenario,
        current_stock: int,
    ) -> dict | None:
        if not self.rule_engine.should_restock(current_stock):
            return None
        existing = await self.db.restock_orders.find_one(
            {
                "inventory_key": inventory_doc["_id"],
                "status": "created",
            }
        )
        if existing is not None:
            return None
        lead_time_days = self._supplier_delay_days(scenario)
        quantity = self.rule_engine.restock_quantity(
            profile,
            scenario,
            current_stock=current_stock,
            lead_time_days=lead_time_days,
        )
        now = datetime.now(UTC)
        order = {
            "_id": f"restock_{inventory_doc['_id']}_{int(now.timestamp())}",
            "inventory_key": inventory_doc["_id"],
            "medicine_name": inventory_doc["medicine_name"],
            "pharmacy_id": inventory_doc["pharmacy_id"],
            "supplier": self.random.choice(SUPPLIERS),
            "quantity": quantity,
            "status": "created",
            "created_at": now,
            "expected_arrival": now + timedelta(days=lead_time_days),
            "lead_time_days": lead_time_days,
            "safety_stock": round(profile.demand_weight * 55 * (lead_time_days + 1.5), 2),
        }
        await self.db.restock_orders.insert_one(order)
        await self.producer.publish(
            StreamEvent(
                type=EventType.RESTOCK_CREATED,
                aggregate_id=order["_id"],
                producer="inventory-service",
                payload={
                    "medicine": order["medicine_name"],
                    "pharmacy_id": order["pharmacy_id"],
                    "supplier": order["supplier"],
                    "quantity": quantity,
                    "expected_arrival": order["expected_arrival"].isoformat(),
                    "lead_time_days": lead_time_days,
                    "safety_stock": order["safety_stock"],
                },
            )
        )
        return order

    def _supplier_delay_days(self, scenario: DemandScenario) -> int:
        base = self.random.choices([1, 2, 3, 5], weights=[0.45, 0.35, 0.15, 0.05])[0]
        if scenario.name == "disease_outbreak":
            return min(7, base + self.random.choice([1, 2]))
        return base

