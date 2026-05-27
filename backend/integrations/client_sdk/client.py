from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from integrations.client_sdk.circuit_breaker import CircuitBreaker
from integrations.client_sdk.exceptions import MediAtlasCircuitOpen
from integrations.client_sdk.models import (
    ClientConfig,
    ForecastQuery,
    InventoryQuery,
    JsonObject,
    NearbyPharmacyQuery,
    SubstituteQuery,
    UnavailableResponse,
)


class MediAtlasClient:
    """Generic HTTP client for external systems that consume MediAtlas APIs."""

    def __init__(self, config: ClientConfig | str, access_token: str | None = None) -> None:
        if isinstance(config, str):
            config = ClientConfig(base_url=config, access_token=access_token)
        self.config = config
        self.breaker = CircuitBreaker(
            failure_threshold=config.circuit_failure_threshold,
            reset_seconds=config.circuit_reset_seconds,
        )
        headers = {"Accept": "application/json"}
        if config.access_token:
            headers["Authorization"] = f"Bearer {config.access_token}"
        self.client = httpx.Client(
            base_url=str(config.base_url).rstrip("/"),
            timeout=config.timeout_seconds,
            headers=headers,
        )

    def close(self) -> None:
        self.client.close()

    def set_access_token(self, access_token: str) -> None:
        self.config.access_token = access_token
        self.client.headers["Authorization"] = f"Bearer {access_token}"

    def __enter__(self) -> MediAtlasClient:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def get_nearby_pharmacies(
        self,
        latitude: float,
        longitude: float,
        medicine: str | None = None,
        radius_km: float = 5.0,
        page: int = 1,
        page_size: int = 25,
    ) -> JsonObject | list[JsonObject]:
        query = NearbyPharmacyQuery(
            latitude=latitude,
            longitude=longitude,
            medicine=medicine,
            radius_km=radius_km,
            page=page,
            page_size=page_size,
        )
        return self._get("/api/v1/pharmacies/nearby", query.model_dump(exclude_none=True))

    def register(
        self,
        email: str,
        password: str,
        role: str = "Consumer",
        pharmacy_id: str | None = None,
    ) -> JsonObject:
        payload = {
            "email": email,
            "password": password,
            "role": role,
            "pharmacy_id": pharmacy_id,
        }
        return self._post("/api/v1/auth/register", {k: v for k, v in payload.items() if v is not None})

    def login(self, email: str, password: str) -> JsonObject:
        response = self._post("/api/v1/auth/login", {"email": email, "password": password})
        if isinstance(response, dict) and response.get("access_token"):
            self.set_access_token(str(response["access_token"]))
        return response

    def get_inventory(
        self,
        medicine: str | None = None,
        pharmacy_id: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float = 5.0,
        page: int = 1,
        page_size: int = 50,
    ) -> JsonObject:
        query = InventoryQuery(
            medicine=medicine,
            pharmacy_id=pharmacy_id,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            page=page,
            page_size=page_size,
        )
        return self._get("/api/v1/inventory", query.model_dump(exclude_none=True))

    def get_substitutes(
        self,
        medicine: str,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float = 5.0,
    ) -> JsonObject:
        query = SubstituteQuery(
            medicine=medicine,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
        )
        return self._get("/api/v1/substitute", query.model_dump(exclude_none=True))

    def get_forecast(self, medicine: str, city: str, horizon_days: int = 7) -> JsonObject:
        query = ForecastQuery(medicine=medicine, city=city, horizon_days=horizon_days)
        return self._get("/api/v1/forecast", query.model_dump())

    def get_stock_alerts(self, page: int = 1, page_size: int = 50) -> JsonObject | list[JsonObject]:
        return self._get("/api/v1/stock-alerts", {"page": page, "page_size": page_size})

    def search_medicine(self, query: str, limit: int = 10) -> JsonObject | list[JsonObject]:
        return self._get("/api/v1/medicine/search", {"q": query, "limit": limit})

    def resolve_medicine(self, query: str) -> JsonObject:
        return self._get("/api/v1/medicine/resolve", {"q": query})

    def register_webhook(
        self,
        url: str,
        events: list[str] | None = None,
        secret: str | None = None,
    ) -> JsonObject:
        payload = {
            "url": url,
            "events": events
            or [
                "LowStockAlert",
                "RestockCompleted",
                "DiseaseOutbreak",
                "DemandSpikeDetected",
                "ForecastUpdated",
            ],
            "secret": secret,
        }
        return self._post("/api/v1/webhooks/register", {k: v for k, v in payload.items() if v is not None})

    def iter_events(
        self,
        event_types: list[str] | None = None,
        timeout_seconds: int = 300,
    ) -> Iterator[JsonObject]:
        params: dict[str, Any] = {"timeout_seconds": timeout_seconds}
        if event_types:
            params["types"] = ",".join(event_types)
        try:
            self.breaker.before_request()
            with self.client.stream("GET", "/api/v1/events/stream", params=params) as response:
                response.raise_for_status()
                self.breaker.record_success()
                yield from self._parse_sse(response.iter_lines())
        except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
            self.breaker.record_failure()
            yield self._fallback("/api/v1/events/stream", repr(exc))
        except MediAtlasCircuitOpen as exc:
            yield self._fallback("/api/v1/events/stream", str(exc))

    def subscribe_events(
        self,
        callback: Callable[[JsonObject], None],
        event_types: list[str] | None = None,
        timeout_seconds: int = 300,
    ) -> None:
        for event in self.iter_events(event_types=event_types, timeout_seconds=timeout_seconds):
            callback(event)

    def _get(self, endpoint: str, params: dict[str, Any]) -> Any:
        return self._request("GET", endpoint, params=params)

    def _post(self, endpoint: str, payload: dict[str, Any]) -> Any:
        return self._request("POST", endpoint, json=payload)

    def _request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        try:
            self.breaker.before_request()
        except MediAtlasCircuitOpen as exc:
            return self._fallback(endpoint, str(exc))

        last_error = "unknown error"
        for attempt in range(self.config.max_retries + 1):
            try:
                response = self.client.request(method, endpoint, params=params, json=json)
                response.raise_for_status()
                self.breaker.record_success()
                return response.json()
            except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                last_error = repr(exc)
                if attempt >= self.config.max_retries:
                    self.breaker.record_failure()
                    break
                time.sleep(self.config.backoff_base_seconds * (2**attempt))
        return self._fallback(endpoint, last_error)

    def _fallback(self, endpoint: str, reason: str) -> JsonObject:
        return UnavailableResponse(
            endpoint=endpoint,
            reason=reason,
            generated_at=datetime.now(UTC),
        ).model_dump(mode="json")

    def _parse_sse(self, lines: Iterator[str]) -> Iterator[JsonObject]:
        event_name = "message"
        data_lines: list[str] = []
        for line in lines:
            if line == "":
                if data_lines and event_name not in {"ready", "heartbeat"}:
                    payload = "\n".join(data_lines)
                    parsed = json.loads(payload)
                    if isinstance(parsed, dict):
                        yield parsed
                event_name = "message"
                data_lines = []
                continue
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data_lines.append(line.removeprefix("data:").strip())
