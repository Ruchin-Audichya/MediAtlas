from pydantic import BaseModel, Field


class SubstituteRequest(BaseModel):
    medicine: str
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    radius_km: float = Field(default=5.0, gt=0, le=50)


class SubstituteCandidate(BaseModel):
    medicine_name: str
    active_ingredient: str
    score: float = Field(ge=0, le=1)
    availability_score: float = Field(ge=0, le=1)
    price_score: float = Field(ge=0, le=1)
    distance_score: float = Field(ge=0, le=1)
    side_effect_similarity: float = Field(ge=0, le=1)
    median_price: float
    nearby_stock: int


class SubstituteResponse(BaseModel):
    medicine: str
    substitutes: list[SubstituteCandidate]

