from dataclasses import dataclass
from datetime import date, datetime
from random import Random

from app.simulator.catalog import MedicineProfile


@dataclass(frozen=True)
class DemandScenario:
    name: str
    stock_decrement_multiplier: float
    restock_multiplier: float
    demand_score_delta: float


BASELINE = DemandScenario("baseline", 1.0, 1.0, 0.0)
FEVER_OUTBREAK = DemandScenario("fever_outbreak", 2.8, 1.4, 0.22)
COLD_SEASON = DemandScenario("cold_season", 2.1, 1.2, 0.16)
FESTIVAL_PERIOD = DemandScenario("festival_period", 1.7, 1.5, 0.12)


class SimulationRuleEngine:
    def __init__(self, seed: int) -> None:
        self.random = Random(seed)

    def scenario_for(
        self,
        profile: MedicineProfile,
        current_time: datetime | None = None,
        outbreak_severity: float = 0.0,
    ) -> DemandScenario:
        now = current_time or datetime.now()
        seasonal = self._seasonal_multiplier(profile, now.date())
        traffic = self._daily_multiplier(now) * self._weekly_multiplier(now)
        outbreak = 1 + outbreak_severity * 2.2
        multiplier = max(0.4, seasonal * traffic * outbreak)
        if outbreak_severity > 0:
            name = "disease_outbreak"
            demand_delta = min(0.45, 0.12 + outbreak_severity * 0.35)
        elif seasonal >= 1.35 and profile.winter_sensitive:
            name = COLD_SEASON.name
            demand_delta = COLD_SEASON.demand_score_delta
        elif seasonal >= 1.25 and profile.festival_sensitive:
            name = FESTIVAL_PERIOD.name
            demand_delta = FESTIVAL_PERIOD.demand_score_delta
        else:
            name = BASELINE.name
            demand_delta = 0.0
        return DemandScenario(
            name=name,
            stock_decrement_multiplier=multiplier,
            restock_multiplier=max(1.0, multiplier * 0.85),
            demand_score_delta=demand_delta,
        )

    def stock_decrement(self, current_stock: int, profile: MedicineProfile, scenario: DemandScenario) -> int:
        base = max(1, int(profile.demand_weight * self.random.randint(2, 10)))
        spike = int(base * scenario.stock_decrement_multiplier)
        return min(current_stock, max(0, spike))

    def restock_quantity(
        self,
        profile: MedicineProfile,
        scenario: DemandScenario,
        current_stock: int = 0,
        lead_time_days: int = 1,
    ) -> int:
        low, high = (40, 120) if profile.demand_weight < 0.6 else (90, 260)
        expected_daily_demand = profile.demand_weight * 55 * scenario.stock_decrement_multiplier
        safety_stock = expected_daily_demand * (lead_time_days + 1.5)
        target_stock = safety_stock + expected_daily_demand * 4
        calculated = max(target_stock - current_stock, self.random.randint(low, high))
        return int(calculated * scenario.restock_multiplier)

    def should_restock(self, current_stock: int) -> bool:
        if current_stock <= 15:
            return True
        return self.random.random() < 0.03

    def _rare_event(self, probability: float) -> bool:
        return self.random.random() < probability

    def _daily_multiplier(self, current_time: datetime) -> float:
        if 6 <= current_time.hour < 12:
            return 1.05
        if 12 <= current_time.hour < 18:
            return 1.35
        if 18 <= current_time.hour < 23:
            return 1.10
        return 0.45

    def _weekly_multiplier(self, current_time: datetime) -> float:
        return 1.22 if current_time.weekday() >= 5 else 1.0

    def _seasonal_multiplier(self, profile: MedicineProfile, current_date: date) -> float:
        category = profile.category
        month = current_date.month
        if month in {12, 1, 2} and (
            profile.winter_sensitive or category in {"cough_cold", "allergy", "supplement"}
        ):
            return 1.45
        if month in {3, 4, 5} and (
            profile.name in {"ORS", "Electral", "Paracetamol", "Dolo650"}
            or category in {"hydration", "fever"}
        ):
            return 1.32
        if month in {6, 7, 8, 9} and (
            category in {"antibiotic", "fever"} or profile.outbreak_sensitive
        ):
            return 1.38
        if month in {10, 11} and profile.festival_sensitive:
            return 1.22
        return 1.0

