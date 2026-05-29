"""Explainable pharmacy ranking contracts.

The existing inventory pipeline already orders pharmacies by stock + distance +
confidence (see ``AvailabilityIntelligenceService._rank_inventory``). This
module exposes a richer, *explainable* ranking on top: each candidate carries
its score breakdown plus human-readable reasons that explain "why pharmacy A
ranked above pharmacy B" — a UX requirement for any AI assistant that needs to
defend its recommendation.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class RankingFactors(BaseModel):
    """Each factor is in [0, 1]; missing inputs degrade gracefully to 0.0."""

    stock: float = Field(ge=0, le=1, default=0.0)
    distance: float = Field(ge=0, le=1, default=0.0)
    forecast: float = Field(ge=0, le=1, default=0.0)
    operating_hours: float = Field(ge=0, le=1, default=0.0)
    delivery: float = Field(ge=0, le=1, default=0.0)
    rating: float = Field(ge=0, le=1, default=0.0)
    confidence: float = Field(ge=0, le=1, default=0.0)


class RankedPharmacy(BaseModel):
    """A pharmacy with its ranking score, the per-factor breakdown, and why."""

    pharmacy_id: str
    name: str | None = None
    city: str | None = None
    score: float = Field(ge=0, le=1)
    factors: RankingFactors
    weights: RankingFactors
    reasons: list[str] = Field(default_factory=list)
    stock: int = 0
    distance_km: float | None = None
    delivery_available: bool = False
    open_now: bool | None = None
    price: float | None = None


class PharmacyRanking(BaseModel):
    """Top-level ranked list with metadata.

    ``explanation_pairs`` contains one short string per adjacent pair in the
    sorted list, e.g. ``"Sharma Pharmacy ranked above City Drugs because it has
    higher stock and is 0.4 km closer."`` This is the explicit "Why A > B"
    artifact the user-experience requirement asks for.
    """

    schema_version: int = 1
    generated_at: datetime
    medicine: str | None = None
    candidates: list[RankedPharmacy] = Field(default_factory=list)
    explanation_pairs: list[str] = Field(default_factory=list)
