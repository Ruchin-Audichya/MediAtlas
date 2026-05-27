import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[2] / "backend" / "services" / "pharmacy-service"
if str(SERVICE_ROOT) not in sys.path:
    sys.path.append(str(SERVICE_ROOT))

from app.generators.pharmacy_generator import PharmacyGenerator


def test_generator_creates_stable_ids_and_valid_ranges() -> None:
    pharmacies = PharmacyGenerator(seed=123).generate_many(25)
    assert len(pharmacies) == 25
    assert pharmacies[0].id == "ph_000001"
    assert all(1 <= pharmacy.rating <= 5 for pharmacy in pharmacies)
    assert all(pharmacy.contact.startswith("+91") for pharmacy in pharmacies)
    assert len({pharmacy.city for pharmacy in pharmacies}) >= 3

