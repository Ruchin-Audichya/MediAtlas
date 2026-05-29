import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from redis.asyncio import Redis

from shared.core.config import Settings, get_settings
from shared.events.redis_stream import get_redis
from shared.observability.metrics import CACHE_EVENTS

T = TypeVar("T")


class CacheTTL:
    INVENTORY_SECONDS = 120
    FORECAST_SECONDS = 1800
    SUBSTITUTE_SECONDS = 3600
    PHARMACY_SECONDS = 600
    AVAILABILITY_SECONDS = 90


class RedisCache:
    def __init__(self, redis: Redis, service_name: str = "gateway-service") -> None:
        self.redis = redis
        self.service_name = service_name

    async def get_json(self, key: str, cache_name: str) -> Any | None:
        raw = await self.redis.get(key)
        if raw is None:
            CACHE_EVENTS.labels(self.service_name, cache_name, "miss").inc()
            return None
        CACHE_EVENTS.labels(self.service_name, cache_name, "hit").inc()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        await self.redis.setex(key, ttl_seconds, json.dumps(value, default=str))

    async def get_or_set(
        self,
        key: str,
        cache_name: str,
        ttl_seconds: int,
        factory: Callable[[], Awaitable[T]],
    ) -> T:
        try:
            cached = await self.get_json(key, cache_name)
            if cached is not None:
                return cached
        except Exception:
            CACHE_EVENTS.labels(self.service_name, cache_name, "unavailable").inc()
        value = await factory()
        try:
            await self.set_json(key, value, ttl_seconds)
        except Exception:
            CACHE_EVENTS.labels(self.service_name, cache_name, "write_failed").inc()
        return value


def stable_cache_key(namespace: str, **parts: Any) -> str:
    raw = json.dumps(parts, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"mediatlas:{namespace}:{digest}"


def get_cache(settings: Settings | None = None, service_name: str = "gateway-service") -> RedisCache:
    return RedisCache(get_redis(settings or get_settings()), service_name=service_name)
