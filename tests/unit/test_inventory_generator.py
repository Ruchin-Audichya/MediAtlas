import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[2] / "backend" / "services" / "inventory-service"
if str(SERVICE_ROOT) not in sys.path:
    sys.path.append(str(SERVICE_ROOT))

from app.simulator.inventory_generator import InventoryGenerator


def test_inventory_generator_creates_realistic_records() -> None:
    pharmacies = [
        {"_id": "ph_000001", "pharmacy_type": "retail", "city": "Mumbai"},
        {"_id": "ph_000002", "pharmacy_type": "chain", "city": "Delhi"},
    ]
    records = InventoryGenerator(seed=123).generate_records(pharmacies, 20)
    assert len(records) == 20
    assert all(record.stock >= 0 for record in records)
    assert all(record.price > 0 for record in records)
    assert {record.pharmacy_id for record in records} == {"ph_000001", "ph_000002"}

