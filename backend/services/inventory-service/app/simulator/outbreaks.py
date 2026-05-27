from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from random import Random

from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.events.redis_stream import RedisStreamProducer
from shared.events.schemas import StreamEvent
from shared.models.enums import EventType


@dataclass(frozen=True)
class DiseaseTemplate:
    disease: str
    affected_medicines: tuple[str, ...]
    duration_range: tuple[int, int]


DISEASE_TEMPLATES = (
    DiseaseTemplate("Flu", ("Dolo650", "Paracetamol", "Crocin", "Vitamin C", "Cough Syrup"), (5, 10)),
    DiseaseTemplate("Viral fever", ("Dolo650", "Paracetamol", "Crocin", "Calpol", "ORS"), (4, 8)),
    DiseaseTemplate("Food poisoning", ("ORS", "Electral", "Pantocid DSR", "Digene"), (3, 6)),
    DiseaseTemplate("Allergy season", ("Allegra 120", "Cetirizine", "Montek LC"), (7, 14)),
)

OUTBREAK_CITIES = (
    "Mumbai",
    "Delhi",
    "Bengaluru",
    "Hyderabad",
    "Chennai",
    "Kolkata",
    "Pune",
    "Jaipur",
    "Lucknow",
)


class DiseaseOutbreakEngine:
    def __init__(self, db: AsyncIOMotorDatabase, producer: RedisStreamProducer, seed: int) -> None:
        self.db = db
        self.producer = producer
        self.random = Random(seed + 101)

    async def maybe_start_outbreak(self) -> dict | None:
        if self.random.random() > 0.04:
            return None
        now = datetime.now(UTC)
        active_count = await self.db.disease_outbreaks.count_documents({"ends_at": {"$gt": now}})
        if active_count >= 5:
            return None
        template = self.random.choice(DISEASE_TEMPLATES)
        city = self.random.choice(OUTBREAK_CITIES)
        duration_days = self.random.randint(*template.duration_range)
        severity = round(self.random.uniform(0.45, 0.95), 2)
        outbreak = {
            "_id": f"outbreak_{city.lower()}_{template.disease.lower().replace(' ', '_')}_{int(now.timestamp())}",
            "type": EventType.DISEASE_OUTBREAK.value,
            "city": city,
            "disease": template.disease,
            "severity": severity,
            "duration_days": duration_days,
            "affected_medicines": list(template.affected_medicines),
            "starts_at": now,
            "ends_at": now + timedelta(days=duration_days),
            "created_at": now,
        }
        await self.db.disease_outbreaks.insert_one(outbreak)
        await self.producer.publish(
            StreamEvent(
                type=EventType.DISEASE_OUTBREAK,
                aggregate_id=outbreak["_id"],
                producer="inventory-service",
                payload={
                    "city": city,
                    "disease": template.disease,
                    "severity": severity,
                    "duration_days": duration_days,
                    "affected_medicines": list(template.affected_medicines),
                },
            )
        )
        return outbreak

    async def active_severity(self, city: str, medicine_name: str) -> float:
        now = datetime.now(UTC)
        cursor = self.db.disease_outbreaks.find(
            {
                "city": city,
                "starts_at": {"$lte": now},
                "ends_at": {"$gt": now},
                "affected_medicines": medicine_name,
            }
        )
        severities = [float(doc["severity"]) async for doc in cursor]
        return max(severities) if severities else 0.0

