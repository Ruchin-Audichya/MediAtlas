import hmac
import hashlib
import json
from datetime import UTC, datetime, timedelta

import httpx
from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis

from shared.core.config import Settings, get_settings
from shared.events.redis_stream import get_redis
from shared.events.schemas import StreamEvent
from shared.models.enums import EventType
from shared.observability.metrics import FAILED_EVENTS
from shared.webhooks.schemas import WebhookDelivery, WebhookRegisterRequest, WebhookRegistration


class WebhookManager:
    def __init__(
        self,
        db: AsyncIOMotorDatabase,
        redis: Redis | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.redis = redis or get_redis(self.settings)

    async def register(self, request: WebhookRegisterRequest) -> WebhookRegistration:
        registration = WebhookRegistration(url=request.url, events=request.events)
        doc = registration.model_dump(mode="json")
        doc["_id"] = registration.id
        if request.secret:
            doc["secret"] = request.secret
        await self.db.webhooks.insert_one(doc)
        return registration

    async def enqueue_event(self, event: StreamEvent) -> int:
        if event.type not in {
            EventType.LOW_STOCK_ALERT,
            EventType.RESTOCK_COMPLETED,
            EventType.DISEASE_OUTBREAK,
            EventType.DEMAND_SPIKE_DETECTED,
            EventType.FORECAST_UPDATED,
        }:
            return 0
        cursor = self.db.webhooks.find({"active": True, "events": event.type.value})
        count = 0
        async for webhook in cursor:
            delivery = WebhookDelivery(
                webhook_id=webhook["_id"],
                event_type=event.type,
                payload=event.model_dump(mode="json"),
            )
            delivery_doc = delivery.model_dump(mode="json")
            delivery_doc["_id"] = delivery.id
            await self.db.webhook_deliveries.insert_one(delivery_doc)
            await self.redis.xadd(
                self.settings.redis_stream_webhooks,
                {"delivery": delivery.model_dump_json()},
                maxlen=500_000,
                approximate=True,
            )
            count += 1
        return count

    async def deliver(self, delivery: WebhookDelivery, max_attempts: int = 5) -> None:
        webhook = await self.db.webhooks.find_one({"_id": delivery.webhook_id, "active": True})
        if webhook is None:
            await self._mark_delivery(delivery.id, "skipped", "Webhook inactive")
            return
        payload = json.dumps(delivery.payload, default=str).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-MediAtlas-Event": delivery.event_type.value,
            "X-MediAtlas-Delivery": delivery.id,
        }
        if webhook.get("secret"):
            headers["X-MediAtlas-Signature"] = hmac.new(
                webhook["secret"].encode("utf-8"),
                payload,
                hashlib.sha256,
            ).hexdigest()
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.post(str(webhook["url"]), content=payload, headers=headers)
            if 200 <= response.status_code < 300:
                await self._mark_delivery(delivery.id, "delivered")
                return
            raise httpx.HTTPStatusError("webhook delivery failed", request=response.request, response=response)
        except Exception as exc:
            attempts = delivery.attempts + 1
            if attempts >= max_attempts:
                FAILED_EVENTS.labels("webhook-manager", delivery.event_type.value).inc()
                await self._mark_delivery(delivery.id, "failed", repr(exc), attempts=attempts)
                return
            delay_seconds = min(900, 2**attempts * 15)
            await self.db.webhook_deliveries.update_one(
                {"_id": delivery.id},
                {
                    "$set": {
                        "status": "retry_scheduled",
                        "attempts": attempts,
                        "next_attempt_at": datetime.now(UTC) + timedelta(seconds=delay_seconds),
                        "last_error": repr(exc),
                    }
                },
            )
            delivery.attempts = attempts
            await self.redis.xadd(
                self.settings.redis_stream_webhooks,
                {"delivery": delivery.model_dump_json()},
                maxlen=500_000,
                approximate=True,
            )

    async def _mark_delivery(
        self,
        delivery_id: str,
        status: str,
        error: str | None = None,
        attempts: int | None = None,
    ) -> None:
        update = {"status": status, "updated_at": datetime.now(UTC)}
        if error:
            update["last_error"] = error
        if attempts is not None:
            update["attempts"] = attempts
        await self.db.webhook_deliveries.update_one({"_id": delivery_id}, {"$set": update})
