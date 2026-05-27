from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from random import Random

from faker import Faker

from shared.models.enums import PharmacyType
from shared.schemas.pharmacy import Pharmacy


@dataclass(frozen=True)
class CityProfile:
    city: str
    latitude: float
    longitude: float
    weight: float
    spread_km: float


INDIAN_CITY_PROFILES: tuple[CityProfile, ...] = (
    CityProfile("Mumbai", 19.0760, 72.8777, 0.13, 18),
    CityProfile("Delhi", 28.6139, 77.2090, 0.12, 22),
    CityProfile("Bengaluru", 12.9716, 77.5946, 0.10, 17),
    CityProfile("Hyderabad", 17.3850, 78.4867, 0.09, 16),
    CityProfile("Chennai", 13.0827, 80.2707, 0.08, 15),
    CityProfile("Kolkata", 22.5726, 88.3639, 0.08, 15),
    CityProfile("Pune", 18.5204, 73.8567, 0.07, 12),
    CityProfile("Ahmedabad", 23.0225, 72.5714, 0.06, 12),
    CityProfile("Jaipur", 26.9124, 75.7873, 0.05, 11),
    CityProfile("Lucknow", 26.8467, 80.9462, 0.05, 11),
    CityProfile("Surat", 21.1702, 72.8311, 0.04, 10),
    CityProfile("Indore", 22.7196, 75.8577, 0.04, 10),
    CityProfile("Kochi", 9.9312, 76.2673, 0.03, 9),
    CityProfile("Nagpur", 21.1458, 79.0882, 0.03, 9),
    CityProfile("Coimbatore", 11.0168, 76.9558, 0.03, 9),
)

PHARMACY_SUFFIXES = (
    "Medical",
    "Pharmacy",
    "Medicos",
    "Wellness",
    "Drug House",
    "Health Mart",
    "Care Chemist",
)

TYPE_WEIGHTS: tuple[tuple[PharmacyType, float], ...] = (
    (PharmacyType.RETAIL, 0.58),
    (PharmacyType.CHAIN, 0.20),
    (PharmacyType.HOSPITAL, 0.10),
    (PharmacyType.ECOM_PARTNER, 0.08),
    (PharmacyType.WHOLESALE, 0.04),
)


class PharmacyGenerator:
    def __init__(self, seed: int) -> None:
        self.random = Random(seed)
        self.faker = Faker("en_IN")
        Faker.seed(seed)

    def generate_many(self, count: int) -> list[Pharmacy]:
        return [self.generate(index) for index in range(1, count + 1)]

    def generate(self, index: int) -> Pharmacy:
        city = self._weighted_choice([(profile, profile.weight) for profile in INDIAN_CITY_PROFILES])
        pharmacy_type = self._weighted_choice(TYPE_WEIGHTS)
        latitude, longitude = self._point_near(city)
        open_hour, close_hour = self._operating_hours(pharmacy_type)
        delivery_available = self._delivery_available(pharmacy_type)
        delivery_radius = self._delivery_radius(pharmacy_type, delivery_available)
        name = f"{self.faker.last_name()} {self.random.choice(PHARMACY_SUFFIXES)}"

        return Pharmacy(
            id=f"ph_{index:06d}",
            name=name,
            city=city.city,
            latitude=latitude,
            longitude=longitude,
            rating=round(self.random.triangular(2.8, 5.0, 4.25), 1),
            delivery_available=delivery_available,
            open_time=time(open_hour, 0),
            close_time=time(close_hour % 24, 0),
            contact=self._contact_number(),
            pharmacy_type=pharmacy_type,
            delivery_radius=delivery_radius,
        )

    def _point_near(self, city: CityProfile) -> tuple[float, float]:
        radius = abs(self.random.gauss(mu=city.spread_km * 0.42, sigma=city.spread_km * 0.25))
        km_per_degree_lat = 110.574
        km_per_degree_lon = 111.320
        lat_delta = radius * self.random.uniform(-1, 1) / km_per_degree_lat
        lon_delta = radius * self.random.uniform(-1, 1) / (
            km_per_degree_lon * max(0.3, abs(self._cos_lat(city.latitude)))
        )
        return round(city.latitude + lat_delta, 6), round(city.longitude + lon_delta, 6)

    def _cos_lat(self, latitude: float) -> float:
        import math

        return math.cos(math.radians(latitude))

    def _operating_hours(self, pharmacy_type: PharmacyType) -> tuple[int, int]:
        if pharmacy_type in {PharmacyType.HOSPITAL, PharmacyType.ECOM_PARTNER}:
            return 0, 24
        open_hour = self.random.choices([7, 8, 9, 10], weights=[0.10, 0.45, 0.35, 0.10])[0]
        close_hour = self.random.choices([20, 21, 22, 23], weights=[0.20, 0.35, 0.35, 0.10])[0]
        return open_hour, close_hour

    def _delivery_available(self, pharmacy_type: PharmacyType) -> bool:
        probability = {
            PharmacyType.RETAIL: 0.42,
            PharmacyType.CHAIN: 0.78,
            PharmacyType.HOSPITAL: 0.22,
            PharmacyType.WHOLESALE: 0.15,
            PharmacyType.ECOM_PARTNER: 0.95,
        }[pharmacy_type]
        return self.random.random() < probability

    def _delivery_radius(self, pharmacy_type: PharmacyType, enabled: bool) -> float:
        if not enabled:
            return 0.0
        ranges = {
            PharmacyType.RETAIL: (1.5, 4.5),
            PharmacyType.CHAIN: (3.0, 8.0),
            PharmacyType.HOSPITAL: (1.0, 3.0),
            PharmacyType.WHOLESALE: (2.0, 6.0),
            PharmacyType.ECOM_PARTNER: (5.0, 12.0),
        }
        low, high = ranges[pharmacy_type]
        return round(self.random.uniform(low, high), 1)

    def _contact_number(self) -> str:
        first_digit = self.random.choice(["6", "7", "8", "9"])
        rest = "".join(str(self.random.randrange(10)) for _ in range(9))
        return f"+91{first_digit}{rest}"

    def _weighted_choice(self, choices):
        values = [choice[0] for choice in choices]
        weights = [choice[1] for choice in choices]
        return self.random.choices(values, weights=weights, k=1)[0]

