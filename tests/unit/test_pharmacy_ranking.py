"""Unit tests for the explainable pharmacy ranking service."""

from __future__ import annotations

from datetime import date, datetime, timezone

from shared.intelligence.pharmacy_ranking import pharmacy_ranking_service
from shared.models.enums import AvailabilityStatus
from shared.schemas.inventory import InventoryIntelligenceItem, InventoryPharmacySummary


def _item(
    *,
    pharmacy_id: str,
    name: str,
    stock: int,
    distance: float | None,
    delivery: bool = False,
    rating: float = 4.0,
    confidence: float = 0.7,
    forecast_risk: float = 0.3,
) -> InventoryIntelligenceItem:
    pharmacy = InventoryPharmacySummary(
        id=pharmacy_id,
        name=name,
        city="Mumbai",
        latitude=19.0,
        longitude=72.0,
        rating=rating,
        delivery_available=delivery,
        pharmacy_type="retail",
    )
    return InventoryIntelligenceItem(
        medicine_id="med_0001",
        medicine_name="Dolo650",
        canonical_medicine="Dolo650",
        generic="Paracetamol",
        brand="Dolo650",
        category="fever",
        manufacturer="Micro Labs",
        stock=stock,
        stock_status=AvailabilityStatus.IN_STOCK if stock > 0 else AvailabilityStatus.OUT_OF_STOCK,
        pharmacy_id=pharmacy_id,
        pharmacy=pharmacy,
        distance_km=distance,
        price=30.0,
        availability_confidence=confidence,
        forecast_risk=forecast_risk,
        forecast="Demand stable over the next day",
        substitutes=[],
        inventory_trend="stable",
        expiry=date(2027, 12, 1),
        last_updated=datetime.now(timezone.utc),
        batch_number="B1",
    )


def test_ranking_sorts_high_stock_close_pharmacies_first() -> None:
    items = [
        _item(pharmacy_id="ph_a", name="Alpha", stock=80, distance=2.5, delivery=False),
        _item(pharmacy_id="ph_b", name="Beta", stock=60, distance=0.5, delivery=True),
        _item(pharmacy_id="ph_c", name="Charlie", stock=5, distance=4.0),
    ]
    ranking = pharmacy_ranking_service.rank(items, medicine="Dolo650", max_radius_km=5.0)
    names = [c.name for c in ranking.candidates]
    # Charlie should rank last (low stock, far).
    assert names[-1] == "Charlie"


def test_explanation_pairs_explain_the_order() -> None:
    items = [
        _item(pharmacy_id="ph_a", name="Alpha", stock=70, distance=0.7),
        _item(pharmacy_id="ph_b", name="Beta", stock=10, distance=2.0),
    ]
    ranking = pharmacy_ranking_service.rank(items, medicine="Dolo650", max_radius_km=5.0)
    assert len(ranking.candidates) == 2
    assert ranking.explanation_pairs
    # The first explanation pair must reference the higher-ranked pharmacy.
    assert ranking.candidates[0].name in ranking.explanation_pairs[0]


def test_factors_and_reasons_are_populated() -> None:
    items = [_item(pharmacy_id="ph_a", name="Alpha", stock=50, distance=1.0, delivery=True)]
    ranking = pharmacy_ranking_service.rank(items)
    assert ranking.candidates[0].factors.stock > 0
    assert ranking.candidates[0].factors.distance > 0
    assert ranking.candidates[0].reasons
