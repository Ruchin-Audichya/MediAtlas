from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from random import Random

import pandas as pd


CITY_WEATHER_BASE = {
    "Mumbai": 0.72,
    "Delhi": 0.64,
    "Bengaluru": 0.48,
    "Hyderabad": 0.52,
    "Chennai": 0.70,
    "Kolkata": 0.68,
    "Pune": 0.46,
    "Jaipur": 0.62,
}

MEDICINE_BASE_DEMAND = {
    "Dolo650": 0.95,
    "Paracetamol": 0.90,
    "Crocin": 0.86,
    "Calpol": 0.72,
    "Vitamin C": 0.64,
    "ORS": 0.70,
    "Benadryl": 0.52,
    "Ascoril LS": 0.50,
    "Metformin 500": 0.55,
    "Telma 40": 0.50,
}


def season_for(day: date) -> str:
    if day.month in {12, 1, 2}:
        return "winter"
    if day.month in {3, 4, 5}:
        return "summer"
    if day.month in {6, 7, 8, 9}:
        return "monsoon"
    return "festival"


def synthesize_feature_dataset(days: int = 240, seed: int = 20260527) -> pd.DataFrame:
    random = Random(seed)
    end_date = date.today()
    rows = []
    for offset in range(days):
        day = end_date - timedelta(days=days - offset)
        season = season_for(day)
        holiday_flag = int(day.month in {10, 11} or (day.month, day.day) in {(1, 26), (8, 15)})
        for city, weather_base in CITY_WEATHER_BASE.items():
            for medicine, medicine_base in MEDICINE_BASE_DEMAND.items():
                category = random.choices(
                    ["retail", "chain", "hospital", "ecom_partner"],
                    weights=[0.58, 0.22, 0.12, 0.08],
                )[0]
                stock_level = max(0, random.gauss(85, 30) * (1.25 - medicine_base * 0.25))
                seasonal_lift = 0.0
                if season == "winter" and medicine in {"Dolo650", "Paracetamol", "Crocin", "Benadryl", "Vitamin C"}:
                    seasonal_lift = 0.25
                if season == "festival" and medicine in {"ORS", "Pantocid DSR", "Digene"}:
                    seasonal_lift = 0.18
                historical_demand = min(1.0, max(0.05, random.gauss(medicine_base + seasonal_lift, 0.08)))
                nearby_demand = historical_demand * random.uniform(15, 80)
                weather_score = min(1.0, max(0.0, random.gauss(weather_base, 0.08)))
                stock_pressure = max(0, 90 - stock_level) * 0.8
                target = (
                    historical_demand * 100
                    + nearby_demand * 0.18
                    + weather_score * 18
                    + holiday_flag * 14
                    + stock_pressure
                    + random.gauss(0, 6)
                )
                rows.append(
                    {
                        "date": day.isoformat(),
                        "season": season,
                        "city": city,
                        "medicine_name": medicine,
                        "stock_level": round(stock_level, 2),
                        "historical_demand": round(historical_demand, 4),
                        "nearby_demand": round(nearby_demand, 4),
                        "weather_score": round(weather_score, 4),
                        "pharmacy_category": category,
                        "holiday_flag": holiday_flag,
                        "target_demand": round(max(0.0, target), 4),
                    }
                )
    return pd.DataFrame(rows)


def write_sample_dataset(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = synthesize_feature_dataset()
    frame.to_csv(path, index=False)
    return path


if __name__ == "__main__":
    output = Path(__file__).resolve().parents[1] / "datasets" / "sample_demand_features.csv"
    write_sample_dataset(output)
    print(f"wrote={output}")

