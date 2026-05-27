import json
import logging
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from tenacity import retry, stop_after_attempt, wait_exponential

from shared.core.config import Settings, get_settings
from shared.events.schemas import StreamEvent
from shared.observability.metrics import FAILED_EVENTS

logger = logging.getLogger(__name__)
EventHandler = Callable[[StreamEvent], Awaitable[None]]


class RedisStreamProducer:
    def __init__(self, redis: Redis, stream_name: str) -> None:
        self.redis = redis
        self.stream_name = stream_name

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=0.2, max=2))
    async def publish(self, event: StreamEvent) -> str:
        event_data = event.model_dump(mode="json")
        return await self.redis.xadd(
            self.stream_name,
            {"event": json.dumps(event_data)},
            maxlen=1_000_000,
            approximate=True,
        )


class RedisStreamConsumer:
    def __init__(
        self,
        redis: Redis,
        stream_name: str,
        group_name: str,
        consumer_name: str,
        dlq_name: str,
        max_attempts: int = 5,
    ) -> None:
        self.redis = redis
        self.stream_name = stream_name
        self.group_name = group_name
        self.consumer_name = consumer_name
        self.dlq_name = dlq_name
        self.max_attempts = max_attempts

    async def ensure_group(self) -> None:
        try:
            await self.redis.xgroup_create(
                self.stream_name, self.group_name, id="0", mkstream=True
            )
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def consume_forever(self, handler: EventHandler, block_ms: int = 5000) -> None:
        await self.ensure_group()
        while True:
            messages = await self.redis.xreadgroup(
                self.group_name,
                self.consumer_name,
                streams={self.stream_name: ">"},
                count=50,
                block=block_ms,
            )
            for _, entries in messages:
                for message_id, fields in entries:
                    await self._handle_message(message_id, fields, handler)

    async def _handle_message(
        self,
        message_id: str,
        fields: dict[bytes, bytes],
        handler: EventHandler,
    ) -> None:
        raw = fields.get(b"event") or fields.get("event")
        try:
            event = StreamEvent.model_validate_json(raw)
            await handler(event)
            await self.redis.xack(self.stream_name, self.group_name, message_id)
        except Exception as exc:
            logger.exception("stream_message_failed", extra={"message_id": message_id})
            await self._retry_or_dlq(message_id, raw, exc)

    async def _retry_or_dlq(self, message_id: str, raw: bytes | str, exc: Exception) -> None:
        event = StreamEvent.model_validate_json(raw)
        event.attempt += 1
        if event.attempt >= self.max_attempts:
            FAILED_EVENTS.labels("redis-stream-consumer", event.type.value).inc()
            await self.redis.xadd(
                self.dlq_name,
                {
                    "event": event.model_dump_json(),
                    "source_message_id": str(message_id),
                    "error": repr(exc),
                },
            )
            await self.redis.xack(self.stream_name, self.group_name, message_id)
            return
        await self.redis.xadd(self.stream_name, {"event": event.model_dump_json()})
        await self.redis.xack(self.stream_name, self.group_name, message_id)


def get_redis(settings: Settings | None = None) -> Redis:
    resolved = settings or get_settings()
    return Redis.from_url(resolved.redis_url, decode_responses=False)
