import logging

from shared.core.config import get_settings
from shared.db.mongo import mongo_manager
from shared.events.redis_stream import RedisStreamConsumer, get_redis
from shared.events.schemas import StreamEvent
from shared.observability.metrics import EVENT_THROUGHPUT
from shared.webhooks.manager import WebhookManager

logger = logging.getLogger(__name__)


class InventoryEventConsumer:
    def __init__(self) -> None:
        self.settings = get_settings()

    async def run(self) -> None:
        mongo_manager.connect()
        await mongo_manager.ensure_indexes()
        redis = get_redis(self.settings)
        consumer = RedisStreamConsumer(
            redis=redis,
            stream_name=self.settings.redis_stream_inventory,
            group_name="inventory-warehouse-writers",
            consumer_name="inventory-consumer-1",
            dlq_name=self.settings.redis_stream_dlq,
        )
        await consumer.consume_forever(self.handle_event)

    async def handle_event(self, event: StreamEvent) -> None:
        await mongo_manager.db.raw_events.insert_one(event.model_dump(mode="json"))
        await WebhookManager(mongo_manager.db).enqueue_event(event)
        EVENT_THROUGHPUT.labels("event-consumer", event.type.value, "processed").inc()
        logger.info("processed_event", extra={"event_id": event.event_id, "type": event.type.value})

