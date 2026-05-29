from tests.conftest import load_service_module

PharmacyGenerator = load_service_module(
    "pharmacy-service", "app.generators.pharmacy_generator"
).PharmacyGenerator


def test_generator_creates_stable_ids_and_valid_ranges() -> None:
    pharmacies = PharmacyGenerator(seed=123).generate_many(25)
    assert len(pharmacies) == 25
    assert pharmacies[0].id == "ph_000001"
    assert all(1 <= pharmacy.rating <= 5 for pharmacy in pharmacies)
    assert all(pharmacy.contact.startswith("+91") for pharmacy in pharmacies)
    assert len({pharmacy.city for pharmacy in pharmacies}) >= 3

