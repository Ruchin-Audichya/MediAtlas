"""Explainable pharmacy ranking.

Builds on the existing inventory enrichment pipeline. Where
``AvailabilityIntelligenceService._rank_inventory`` returns *ordered* items
(stock then distance then confidence), this module returns a richer
``PharmacyRanking`` shape that includes:

  - per-factor weighted score breakdown (stock, distance, forecast, hours,
    delivery, rating, confidence),
  - human-readable reasons explaining each pharmacy's score,
  - explicit "A ranked above B because…" pairwise explanations.

The score is a transparent linear blend of the factors. Weights are exposed
so consumers know exactly how the order was derived.
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Iterable

from shared.schemas.common import utc_now
from shared.schemas.inventory import InventoryIntelligenceItem
from shared.schemas.pharmacy_ranking import (
    PharmacyRanking,
    RankedPharmacy,
    RankingFactors,
)

# Weights are tuned for the "user wants nearby, in-stock medicine" case.
# They are exposed in the response so callers know how the score was computed
# and can reproduce or override it.
_DEFAULT_WEIGHTS = RankingFactors(
    stock=0.30,
    distance=0.25,
    forecast=0.10,
    operating_hours=0.10,
    delivery=0.05,
    rating=0.10,
    confidence=0.10,
)


def _normalize_distance(distance_km: float | None, max_radius: float = 5.0) -> float:
    if distance_km is None:
        return 0.0
    return max(0.0, 1.0 - (distance_km / max(0.1, max_radius)))


def _normalize_stock(stock: int) -> float:
    if stock <= 0:
        return 0.0
    return min(1.0, stock / 80.0)


def _normalize_rating(rating: float | None) -> float:
    if rating is None:
        return 0.0
    return max(0.0, min(1.0, (rating - 1.0) / 4.0))


def _open_now(open_time: time | None, close_time: time | None, now: datetime) -> bool | None:
    if open_time is None or close_time is None:
        return None
    current = now.time()
    if open_time <= close_time:
        return open_time <= current <= close_time
    # Overnight pharmacies (e.g., 22:00 -> 06:00).
    return current >= open_time or current <= close_time


def _factor_reasons(factors: RankingFactors, item: InventoryIntelligenceItem) -> list[str]:
    """Produce up to 3 short human-readable reasons for the score."""
    reasons: list[str] = []
    if factors.stock >= 0.6:
        reasons.append(f"strong stock ({item.stock} units)")
    elif factors.stock > 0:
        reasons.append(f"limited stock ({item.stock} units)")
    if item.distance_km is not None:
        if factors.distance >= 0.7:
            reasons.append(f"very close ({item.distance_km:.1f} km)")
        elif factors.distance >= 0.3:
            reasons.append(f"reasonably close ({item.distance_km:.1f} km)")
    if factors.forecast >= 0.65:
        reasons.append("low shortage risk")
    if factors.delivery >= 0.5 and item.pharmacy and item.pharmacy.delivery_available:
        reasons.append("delivery available")
    if factors.confidence >= 0.7:
        reasons.append("high availability confidence")
    return reasons[:3]


def _explain_pair(higher: RankedPharmacy, lower: RankedPharmacy) -> str:
    parts: list[str] = []
    if higher.stock != lower.stock:
        if higher.stock > lower.stock:
            parts.append(f"more stock ({higher.stock} vs {lower.stock})")
        else:
            parts.append(f"fewer units but other factors favored ({higher.stock} vs {lower.stock})")
    if higher.distance_km is not None and lower.distance_km is not None:
        delta = lower.distance_km - higher.distance_km
        if delta > 0.05:
            parts.append(f"is {delta:.1f} km closer")
    if higher.delivery_available and not lower.delivery_available:
        parts.append("offers delivery")
    if higher.factors.confidence > lower.factors.confidence + 0.05:
        parts.append("higher availability confidence")
    if not parts:
        parts.append("better composite of stock, distance, and confidence")
    return f"{higher.name or higher.pharmacy_id} ranked above {lower.name or lower.pharmacy_id} because it has " + " and ".join(parts) + "."


class PharmacyRankingService:
    """Ranks the inventory items already enriched by the gateway.

    Reuses ``InventoryIntelligenceItem`` instead of going back to Mongo, so
    this service composes safely on top of the existing intelligence and the
    same in-memory items can be ranked, summarized, and rendered.
    """

    def __init__(self, weights: RankingFactors | None = None) -> None:
        self.weights = weights or _DEFAULT_WEIGHTS

    def rank(
        self,
        items: Iterable[InventoryIntelligenceItem],
        *,
        medicine: str | None = None,
        max_radius_km: float = 5.0,
        now: datetime | None = None,
    ) -> PharmacyRanking:
        timestamp = now or utc_now()
        candidates: list[RankedPharmacy] = []
        for item in items:
            stock = _normalize_stock(item.stock)
            distance = _normalize_distance(item.distance_km, max_radius_km)
            forecast = max(0.0, 1.0 - item.forecast_risk)
            confidence = item.availability_confidence
            delivery = (
                1.0
                if item.pharmacy and item.pharmacy.delivery_available
                else 0.0
            )
            rating = _normalize_rating(item.pharmacy.rating if item.pharmacy else None)
            # Operating hours: we don't have open/close in the enriched item
            # today, so we conservatively score it as 0.5 ("unknown").
            operating_hours = 0.5

            factors = RankingFactors(
                stock=stock,
                distance=distance,
                forecast=forecast,
                operating_hours=operating_hours,
                delivery=delivery,
                rating=rating,
                confidence=confidence,
            )
            score = (
                factors.stock * self.weights.stock
                + factors.distance * self.weights.distance
                + factors.forecast * self.weights.forecast
                + factors.operating_hours * self.weights.operating_hours
                + factors.delivery * self.weights.delivery
                + factors.rating * self.weights.rating
                + factors.confidence * self.weights.confidence
            )
            score = round(min(1.0, max(0.0, score)), 4)
            ranked = RankedPharmacy(
                pharmacy_id=item.pharmacy_id,
                name=item.pharmacy.name if item.pharmacy else None,
                city=item.pharmacy.city if item.pharmacy else None,
                score=score,
                factors=factors,
                weights=self.weights,
                stock=item.stock,
                distance_km=item.distance_km,
                delivery_available=bool(item.pharmacy and item.pharmacy.delivery_available),
                price=item.price,
            )
            ranked.reasons = _factor_reasons(factors, item)
            candidates.append(ranked)

        candidates.sort(key=lambda c: c.score, reverse=True)
        explanations = [
            _explain_pair(candidates[i], candidates[i + 1])
            for i in range(len(candidates) - 1)
        ]
        return PharmacyRanking(
            generated_at=timestamp,
            medicine=medicine,
            candidates=candidates,
            explanation_pairs=explanations,
        )


pharmacy_ranking_service = PharmacyRankingService()
