"""Availability-intelligence composition engine.

Composes the existing MediAtlas intelligence components into the single response
MediFast needs to answer "Dolo near me". The design goals:

- **No duplication.** Reuses ``MedicineRegistry``, ``InventoryIntelligenceBuilder``,
  ``SubstituteEngine``, and ``DemandForecaster`` rather than reimplementing them.
- **Independent degradation.** Each section is gathered concurrently and wrapped
  in its own try/except, so one slow or failing component never collapses the
  whole response. A failed section is marked ``degraded`` and the top-level
  ``partial`` flag is set.
- **Stable boundary.** Returns operational context only. No conversational text,
  no dosing or safety language; that stays in the calling system.
"""

from __future__ import annotations

import asyncio
import logging

from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.intelligence.forecasting import DemandForecaster
from shared.intelligence.inventory_enrichment import InventoryIntelligenceBuilder
from shared.intelligence.medicine_registry import medicine_registry
from shared.intelligence.substitutes import SubstituteEngine
from shared.repositories.inventory_repository import InventoryRepository
from shared.repositories.pharmacy_repository import PharmacyRepository
from shared.schemas.availability import (
    AvailabilityIntelligenceResponse,
    AvailabilitySummary,
    ForecastSection,
    InventorySection,
    ResolvedMedicine,
    SubstituteSection,
)
from shared.schemas.common import utc_now
from shared.schemas.inventory import InventoryIntelligenceItem

logger = logging.getLogger(__name__)

# A composed response should never wait on a single slow section. Each section
# gets a bounded budget; on timeout it degrades rather than blocking the caller.
SECTION_TIMEOUT_SECONDS = 3.5
# Below this confidence we treat the query as unresolved and skip downstream
# lookups, because querying inventory for a low-confidence guess wastes work and
# can surface misleading "out of stock" signals for the wrong medicine.
MIN_RESOLVE_CONFIDENCE = 0.62
# Above this forecast shortage risk we proactively flag substitutes even when
# stock currently exists, so callers can pre-empt an imminent shortage.
SHORTAGE_SUBSTITUTE_THRESHOLD = 0.70


class AvailabilityIntelligenceService:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.db = db
        self.inventory_repo = InventoryRepository(db)
        self.pharmacy_repo = PharmacyRepository(db)
        self.enricher = InventoryIntelligenceBuilder(db)
        self.substitutes = SubstituteEngine(db)
        self.forecaster = DemandForecaster(db)

    async def compose(
        self,
        query: str,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float = 5.0,
        city: str | None = None,
        include_forecast: bool = True,
        include_substitutes: bool = True,
        inventory_limit: int = 10,
    ) -> AvailabilityIntelligenceResponse:
        resolved = self._resolve(query)
        location = (
            {"latitude": latitude, "longitude": longitude}
            if latitude is not None and longitude is not None
            else None
        )

        # If we cannot confidently resolve the medicine, return early with a
        # clear, non-misleading response instead of guessing downstream.
        if resolved.resolved_name is None:
            return AvailabilityIntelligenceResponse(
                generated_at=utc_now(),
                query=query,
                city=city,
                location=location,
                partial=False,
                medicine=resolved,
                summary=AvailabilitySummary(available_nearby=False),
                inventory=InventorySection(status="empty", detail="medicine not resolved"),
                substitutes=SubstituteSection(status="empty", detail="medicine not resolved"),
                forecast=ForecastSection(status="empty", detail="medicine not resolved"),
            )

        canonical = resolved.resolved_name
        inventory_section, substitute_section, forecast_section = await asyncio.gather(
            self._safe_inventory(canonical, latitude, longitude, radius_km, inventory_limit),
            self._safe_substitutes(canonical, latitude, longitude, radius_km, include_substitutes),
            self._safe_forecast(canonical, city, include_forecast),
        )

        summary = self._summarize(inventory_section, forecast_section)
        partial = "degraded" in {
            inventory_section.status,
            substitute_section.status,
            forecast_section.status,
        }
        return AvailabilityIntelligenceResponse(
            generated_at=utc_now(),
            query=query,
            city=city,
            location=location,
            partial=partial,
            medicine=resolved,
            summary=summary,
            inventory=inventory_section,
            substitutes=substitute_section,
            forecast=forecast_section,
        )

    def _resolve(self, query: str) -> ResolvedMedicine:
        response = medicine_registry.resolve_response(query)
        top = response.matches[0] if response.matches else None
        if top is None or response.confidence < MIN_RESOLVE_CONFIDENCE:
            return ResolvedMedicine(
                query=query,
                resolved_name=None,
                confidence=response.confidence,
            )
        return ResolvedMedicine(
            query=query,
            resolved_name=response.resolved_name,
            generic=top.active_ingredient,
            category=top.category,
            confidence=response.confidence,
            match_reason=top.match_reason,
            aliases=top.aliases,
        )

    async def _safe_inventory(
        self,
        medicine: str,
        latitude: float | None,
        longitude: float | None,
        radius_km: float,
        limit: int,
    ) -> InventorySection:
        try:
            return await asyncio.wait_for(
                self._inventory(medicine, latitude, longitude, radius_km, limit),
                timeout=SECTION_TIMEOUT_SECONDS,
            )
        except (TimeoutError, asyncio.TimeoutError):
            logger.warning("availability_inventory_timeout", extra={"medicine": medicine})
            return InventorySection(status="degraded", detail="inventory lookup timed out")
        except Exception:
            logger.exception("availability_inventory_failed", extra={"medicine": medicine})
            return InventorySection(status="degraded", detail="inventory lookup failed")

    async def _inventory(
        self,
        medicine: str,
        latitude: float | None,
        longitude: float | None,
        radius_km: float,
        limit: int,
    ) -> InventorySection:
        pharmacy_ids = None
        if latitude is not None and longitude is not None:
            nearby = await self.pharmacy_repo.nearby(latitude, longitude, radius_km, 1, 1000)
            pharmacy_ids = [str(doc["_id"]) for doc in nearby]
            if not pharmacy_ids:
                return InventorySection(status="empty", detail="no pharmacies in radius")
        docs = await self.inventory_repo.search(
            medicine, None, pharmacy_ids, page=1, page_size=max(limit * 3, limit)
        )
        if not docs:
            return InventorySection(status="empty", detail="no stock found")
        items = await self.enricher.enrich(docs, latitude, longitude)
        items = self._rank_inventory(items)[:limit]
        return InventorySection(status="ok", total_in_radius=len(docs), items=items)

    def _rank_inventory(
        self, items: list[InventoryIntelligenceItem]
    ) -> list[InventoryIntelligenceItem]:
        """Rank by in-stock first, then proximity, then availability confidence.

        Distance may be ``None`` when the caller gives no location, so it sorts
        last with a large sentinel to keep ordering stable.
        """

        def key(item: InventoryIntelligenceItem) -> tuple[int, float, float]:
            in_stock = 1 if item.stock > 0 else 0
            distance = item.distance_km if item.distance_km is not None else 1e9
            return (in_stock, -distance, item.availability_confidence)

        return sorted(items, key=key, reverse=True)

    async def _safe_substitutes(
        self,
        medicine: str,
        latitude: float | None,
        longitude: float | None,
        radius_km: float,
        include: bool,
    ) -> SubstituteSection:
        if not include:
            return SubstituteSection(status="empty", detail="substitutes not requested")
        try:
            result = await asyncio.wait_for(
                self.substitutes.recommend(medicine, latitude, longitude, radius_km),
                timeout=SECTION_TIMEOUT_SECONDS,
            )
            if not result.substitutes:
                return SubstituteSection(status="empty", detail="no substitutes found")
            return SubstituteSection(status="ok", items=result.substitutes)
        except (TimeoutError, asyncio.TimeoutError):
            logger.warning("availability_substitutes_timeout", extra={"medicine": medicine})
            return SubstituteSection(status="degraded", detail="substitute lookup timed out")
        except Exception:
            logger.exception("availability_substitutes_failed", extra={"medicine": medicine})
            return SubstituteSection(status="degraded", detail="substitute lookup failed")

    async def _safe_forecast(
        self,
        medicine: str,
        city: str | None,
        include: bool,
    ) -> ForecastSection:
        if not include:
            return ForecastSection(status="empty", detail="forecast not requested")
        if not city:
            return ForecastSection(status="empty", detail="city required for forecast")
        try:
            forecast = await asyncio.wait_for(
                self.forecaster.predict(medicine, city, horizon_days=7),
                timeout=SECTION_TIMEOUT_SECONDS,
            )
            return ForecastSection(status="ok", forecast=forecast)
        except (TimeoutError, asyncio.TimeoutError):
            logger.warning("availability_forecast_timeout", extra={"medicine": medicine})
            return ForecastSection(status="degraded", detail="forecast timed out")
        except Exception:
            logger.exception("availability_forecast_failed", extra={"medicine": medicine})
            return ForecastSection(status="degraded", detail="forecast failed")

    def _summarize(
        self,
        inventory: InventorySection,
        forecast: ForecastSection,
    ) -> AvailabilitySummary:
        in_stock_items = [item for item in inventory.items if item.stock > 0]
        available = bool(in_stock_items)
        best = None
        if in_stock_items:
            # Best = closest in-stock pharmacy when distance is known, else the
            # highest-confidence in-stock record.
            with_distance = [i for i in in_stock_items if i.distance_km is not None]
            if with_distance:
                best = min(with_distance, key=lambda i: i.distance_km)  # type: ignore[arg-type]
            else:
                best = max(in_stock_items, key=lambda i: i.availability_confidence)

        shortage_risk = 0.0
        if forecast.status == "ok" and forecast.forecast and forecast.forecast.points:
            shortage_risk = max(point.shortage_risk for point in forecast.forecast.points)
        elif in_stock_items:
            shortage_risk = max(item.forecast_risk for item in in_stock_items)

        recommend_substitutes = (not available) or shortage_risk >= SHORTAGE_SUBSTITUTE_THRESHOLD

        return AvailabilitySummary(
            available_nearby=available,
            best_pharmacy_id=best.pharmacy_id if best else None,
            best_pharmacy_name=(best.pharmacy.name if best and best.pharmacy else None),
            nearest_distance_km=(best.distance_km if best else None),
            max_stock_nearby=max((item.stock for item in in_stock_items), default=0),
            shortage_risk=round(shortage_risk, 4),
            recommend_substitutes=recommend_substitutes,
        )
