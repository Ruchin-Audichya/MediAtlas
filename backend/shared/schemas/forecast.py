from datetime import date

from pydantic import BaseModel, Field


class ForecastRequest(BaseModel):
    medicine: str
    city: str
    horizon_days: int = Field(default=7, ge=1, le=30)


class ForecastPoint(BaseModel):
    date: date
    expected_demand: float
    lower_bound: float
    upper_bound: float
    shortage_risk: float = Field(ge=0, le=1)


class ForecastResponse(BaseModel):
    medicine: str
    city: str
    trend: str
    mape: float | None = None
    rmse: float | None = None
    points: list[ForecastPoint]

