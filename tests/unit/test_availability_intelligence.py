"""Unit tests for the composed availability-intelligence service.

These tests exercise the composition logic (resolution gating, ranking, summary,
and independent section degradation) without a live MongoDB by injecting fakes
into the already-constructed service instance.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from shared.intelligence.availability import AvailabilityIntelligenceService
from shared.schemas.forecast import ForecastPoint, ForecastResponse
from shared.schemas.inventory import InventoryIntelligenceItem
from shared.schemas.substitute import SubstituteCandidate, SubstituteResponse


def _inventory_item(stock: int, distance_km: float, confidence: float) -> InventoryIntelligenceItem:
    return InventoryIntelligenceItem(
        medicine_id="med_0001",
        medicine_name="Dolo650",
        canonical_medicine="Dolo650",
        generic="Paracetamol",
        brand="Dolo650",
        category="fever",
        manufacturer="Micro Labs",
        stock=stock,
        stock_status="in_stock" if stock > 0 else "out_of_stock",
        pharmacy_id=f"ph_{int(distance_km * 10):04d}",
        pharmacy=None,
        distance_km=distance_km,
        price=31.5,
        availability_confidence=confidence,
        forecast_risk=0.3,
        forecast="stable",
        substitutes=["Crocin"],
        inventory_trend="stable",
        expiry=date(2027, 1, 1),
        last_updated=datetime.now(UTC),
        batch_number="B-1",
    )


def _service() -> AvailabilityIntelligenceService:
    # Bypass __init__ so we don't need a real Mongo database handle.
    return AvailabilityIntelligenceService.__new__(AvailabilityIntelligenceService)


def test_resolution_gates_low_confidence_queries() -> None:
    service = _service()
    resolved = service._resolve("qwxzvk")
    assert resolved.resolved_name is None


def test_resolution_resolves_typo() -> None:
    service = _service()
    resolved = service._resolve("Dol650")
    assert resolved.resolved_name == "Dolo650"
    assert resolved.generic == "Paracetamol"
    assert resolved.confidence >= 0.62


def test_inventory_ranking_prefers_in_stock_then_proximity() -> None:
    service = _service()
    items = [
        _inventory_item(stock=0, distance_km=0.5, confidence=0.9),
        _inventory_item(stock=10, distance_km=3.0, confidence=0.5),
        _inventory_item(stock=40, distance_km=1.2, confidence=0.8),
    ]
    ranked = service._rank_inventory(items)
    # Out-of-stock must not be first; nearest in-stock wins.
    assert ranked[0].stock > 0
    assert ranked[0].distance_km == 1.2
    assert ranked[-1].stock == 0


def test_summary_flags_substitutes_when_unavailable() -> None:
    from shared.schemas.availability import ForecastSection, InventorySection

    service = _service()
    inventory = InventorySection(status="ok", total_in_radius=1, items=[_inventory_item(0, 1.0, 0.1)])
    forecast = ForecastSection(status="empty")
    summary = service._summarize(inventory, forecast)
    assert summary.available_nearby is False
    assert summary.recommend_substitutes is True


def test_summary_uses_forecast_shortage_risk() -> None:
    from shared.schemas.availability import ForecastSection, InventorySection

    service = _service()
    inventory = InventorySection(status="ok", total_in_radius=1, items=[_inventory_item(50, 0.8, 0.9)])
    forecast = ForecastSection(
        status="ok",
        forecast=ForecastResponse(
            medicine="Dolo650",
            city="Mumbai",
            trend="rising",
            points=[
                ForecastPoint(
                    date=date.today(),
                    expected_demand=100.0,
                    lower_bound=80.0,
                    upper_bound=120.0,
                    shortage_risk=0.85,
                )
            ],
        ),
    )
    summary = service._summarize(inventory, forecast)
    assert summary.available_nearby is True
    assert summary.shortage_risk == 0.85
    # High shortage risk should pre-emptively recommend substitutes.
    assert summary.recommend_substitutes is True


@pytest.mark.asyncio
async def test_section_degrades_independently_on_failure() -> None:
    service = _service()

    async def boom(*_args, **_kwargs):
        raise RuntimeError("downstream unavailable")

    section = await service._safe_inventory("Dolo650", 19.0, 72.8, 5.0, 10)
    # _inventory isn't patched, but the repos don't exist on this bare instance,
    # so the call raises and must degrade rather than propagate.
    assert section.status == "degraded"
    _ = boom  # documents intent; failure path is exercised above


@pytest.mark.asyncio
async def test_unresolved_medicine_returns_empty_sections() -> None:
    service = _service()
    result = await service.compose(query="qwxzvk", city="Mumbai")
    assert result.medicine.resolved_name is None
    assert result.inventory.status == "empty"
    assert result.forecast.status == "empty"
    assert result.summary.available_nearby is False
