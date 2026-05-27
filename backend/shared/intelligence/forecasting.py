from datetime import date, timedelta
from statistics import mean

from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.intelligence.medicine_registry import medicine_lookup_key, medicine_registry
from shared.schemas.forecast import ForecastPoint, ForecastResponse


def season_for(day: date) -> str:
    if day.month in {12, 1, 2}:
        return "winter"
    if day.month in {3, 4, 5}:
        return "summer"
    if day.month in {6, 7, 8, 9}:
        return "monsoon"
    return "festival"


def holiday_flag(day: date) -> int:
    fixed_holidays = {(1, 26), (8, 15), (10, 2), (12, 25)}
    return int((day.month, day.day) in fixed_holidays or day.month in {10, 11})


def weather_score(city: str, season: str) -> float:
    humid_cities = {"Mumbai", "Chennai", "Kolkata", "Kochi"}
    cold_sensitive = {"Delhi", "Jaipur", "Lucknow"}
    if season == "winter" and city in cold_sensitive:
        return 0.82
    if season == "monsoon" and city in humid_cities:
        return 0.74
    if season == "festival":
        return 0.66
    return 0.48


class DemandForecaster:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.db = db

    async def predict(self, medicine: str, city: str, horizon_days: int) -> ForecastResponse:
        resolved = medicine_registry.resolve(medicine)
        normalized = medicine_lookup_key(medicine)
        profile = resolved.profile if resolved else None
        base_weight = profile.demand_weight if profile else 0.55
        aggregate = await self._current_city_signal(normalized, city)
        outbreak = await self._active_outbreak_signal(city, profile.name if profile else medicine)
        base_demand = max(12.0, aggregate["mean_demand"] * 85 + base_weight * 55)
        points: list[ForecastPoint] = []
        values = []
        for offset in range(1, horizon_days + 1):
            day = date.today() + timedelta(days=offset)
            season = season_for(day)
            weather = weather_score(city, season)
            holiday = holiday_flag(day)
            trend_multiplier = (
                1
                + (weather * 0.18)
                + (holiday * 0.16)
                + (base_weight * 0.10)
                + (outbreak * 0.42)
            )
            shortage_pressure = max(0.0, 1 - aggregate["mean_stock"] / 80) * 0.60
            expected = base_demand * trend_multiplier * (1 + shortage_pressure)
            expected *= 1 + (offset / max(horizon_days, 1)) * 0.04
            values.append(expected)
            points.append(
                ForecastPoint(
                    date=day,
                    expected_demand=round(expected, 2),
                    lower_bound=round(expected * 0.82, 2),
                    upper_bound=round(expected * 1.22, 2),
                    shortage_risk=round(
                        min(1.0, shortage_pressure + base_weight * 0.25 + outbreak * 0.35),
                        4,
                    ),
                )
            )
        trend = "rising" if values[-1] > values[0] * 1.05 else "stable"
        return ForecastResponse(
            medicine=profile.name if profile else medicine,
            city=city,
            trend=trend,
            points=points,
        )

    async def _current_city_signal(self, normalized_medicine: str, city: str) -> dict[str, float]:
        pipeline = [
            {
                "$lookup": {
                    "from": "pharmacies",
                    "localField": "pharmacy_id",
                    "foreignField": "_id",
                    "as": "pharmacy",
                }
            },
            {"$unwind": "$pharmacy"},
            {
                "$match": {
                    "medicine_name_normalized": normalized_medicine,
                    "pharmacy.city": {"$regex": f"^{city}$", "$options": "i"},
                }
            },
            {
                "$group": {
                    "_id": None,
                    "stocks": {"$push": "$stock"},
                    "demand_scores": {"$push": "$demand_score"},
                }
            },
        ]
        rows = [doc async for doc in self.db.inventory.aggregate(pipeline)]
        if not rows:
            return {"mean_stock": 40.0, "mean_demand": 0.50}
        row = rows[0]
        return {
            "mean_stock": float(mean(row["stocks"])) if row["stocks"] else 40.0,
            "mean_demand": float(mean(row["demand_scores"])) if row["demand_scores"] else 0.50,
        }

    async def _active_outbreak_signal(self, city: str, medicine_name: str) -> float:
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        cursor = self.db.disease_outbreaks.find(
            {
                "city": {"$regex": f"^{city}$", "$options": "i"},
                "starts_at": {"$lte": now},
                "ends_at": {"$gt": now},
                "affected_medicines": medicine_name,
            }
        )
        severities = [float(doc["severity"]) async for doc in cursor]
        return max(severities) if severities else 0.0
