from datetime import date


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

