from datetime import UTC, date, datetime

from shared.intelligence.inventory_enrichment import InventoryIntelligenceBuilder


def test_inventory_enrichment_shapes_ai_ready_response() -> None:
    builder = InventoryIntelligenceBuilder.__new__(InventoryIntelligenceBuilder)
    item = builder._enrich_doc(
        {
            "medicine_id": "med_0001",
            "medicine_name": "Dolo650",
            "pharmacy_id": "pharm_1",
            "stock": 22,
            "price": 31.5,
            "expiry": date(2027, 1, 1),
            "last_updated": datetime.now(UTC),
            "demand_score": 0.7,
            "batch_number": "BATCH-1",
            "manufacturer": "Micro Labs",
            "availability_status": "in_stock",
        },
        {
            "_id": "pharm_1",
            "name": "Care Pharmacy",
            "city": "Jaipur",
            "latitude": 26.9124,
            "longitude": 75.7873,
            "rating": 4.6,
            "delivery_available": True,
            "pharmacy_type": "retail",
        },
        26.91,
        75.78,
    )
    assert item.generic == "Paracetamol"
    assert item.stock == 22
    assert item.pharmacy is not None
    assert item.distance_km is not None
    assert item.availability_confidence > 0
    assert item.forecast_risk > 0
    assert item.substitutes
