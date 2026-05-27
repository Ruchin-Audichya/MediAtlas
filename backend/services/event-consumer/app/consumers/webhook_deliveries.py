import logging

from shared.core.config import get_settings
from shared.db.mongo import mongo_manager
from shared.events.redis_stream import get_redis
from shared.observability.metrics import EVENT_THROUGHPUT, FAILED_EVENTS
from shared.webhooks.manager import WebhookManager
from shared.webhooks.schemas import WebhookDelivery

logger = logging.getLogger(__name__)


class WebhookDeliveryConsumer:
    def __init__(self) -> None:
        self.settings = get_settings()

    async def run(self) -> None:
        mongo_manager.connect()
        await mongo_manager.ensure_indexes()
        redis = get_redis(self.settings)
        group_name = "webhook-delivery-workers"
        try:
            await redis.xgroup_create(
                self.settings.redis_stream_webhooks,
                group_name,
                id="0",
                mkstream=True,
            )
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                raise
        manager = WebhookManager(mongo_manager.db, redis=redis, settings=self.settings)
        while True:
            messages = await redis.xreadgroup(
                group_name,
                "webhook-consumer-1",
                streams={self.settings.redis_stream_webhooks: ">"},
                count=25,
                block=5000,
            )
            for _, entries in messages:
                for message_id, fields in entries:
                    await self._handle_message(redis, manager, group_name, message_id, fields)

    async def _handle_message(
        self,
        redis,
        manager: WebhookManager,
        group_name: str,
        message_id: str,
        fields: dict,
    ) -> None:
        raw = fields.get(b"delivery") or fields.get("delivery")
        try:
            delivery = WebhookDelivery.model_validate_json(raw)
            await manager.deliver(delivery)
            await redis.xack(self.settings.redis_stream_webhooks, group_name, message_id)
            EVENT_THROUGHPUT.labels(
                "webhook-consumer",
                delivery.event_type.value,
                "delivered",
            ).inc()
            logger.info(
                "webhook_delivery_processed",
                extra={"delivery_id": delivery.id, "event_type": delivery.event_type.value},
            )
        except Exception:
            FAILED_EVENTS.labels("webhook-consumer", "WebhookDelivery").inc()
            logger.exception("webhook_delivery_message_failed", extra={"message_id": message_id})
            await redis.xack(self.settings.redis_stream_webhooks, group_name, message_id)
