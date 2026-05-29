"""Unit tests for the end-user-centric view assembler."""

from __future__ import annotations

from shared.intelligence.drug_knowledge import drug_knowledge
from shared.intelligence.user_view import build_user_view
from shared.schemas.ai_context import AIContextPacket, PacketMeta
from shared.schemas.availability import (
    AvailabilityIntelligenceResponse,
    AvailabilitySummary,
    ForecastSection,
    InventorySection,
    ResolvedMedicine,
    SubstituteSection,
)
from shared.schemas.common import utc_now


def _packet(*, available: bool = True, with_drug: bool = True) -> AIContextPacket:
    medicine = ResolvedMedicine(
        query="Dolo",
        resolved_name="Dolo650",
        generic="Paracetamol",
        category="fever",
        confidence=1.0,
    )
    summary = AvailabilitySummary(
        available_nearby=available,
        best_pharmacy_id="ph_1" if available else None,
        best_pharmacy_name="Sharma Pharmacy" if available else None,
        nearest_distance_km=1.2 if available else None,
        max_stock_nearby=22 if available else 0,
        shortage_risk=0.5,
        recommend_substitutes=not available,
    )
    availability = AvailabilityIntelligenceResponse(
        generated_at=utc_now(),
        query="Dolo",
        partial=False,
        medicine=medicine,
        summary=summary,
        inventory=InventorySection(status="ok", total_in_radius=37, items=[]),
        substitutes=SubstituteSection(status="empty"),
        forecast=ForecastSection(status="empty"),
    )
    drug = drug_knowledge.info("Dolo650") if with_drug else None
    return AIContextPacket(
        generated_at=utc_now(),
        query="Dolo",
        medicine=medicine,
        summary=summary,
        availability=availability,
        drug=drug,
        interactions=drug_knowledge.interactions_for(["Dolo650"]),
        facts=[],
        meta=PacketMeta(),
    )


def test_user_view_builds_one_liner_when_available() -> None:
    view = build_user_view(_packet(available=True))
    assert view.medicine == "Dolo650"
    assert "Dolo650" in view.one_liner
    assert view.available_nearby is True
    assert view.must_know_warnings or view.common_side_effects


def test_user_view_when_unavailable_says_so_clearly() -> None:
    view = build_user_view(_packet(available=False))
    assert view.available_nearby is False
    assert "not available" in view.one_liner.lower()


def test_user_view_includes_disclaimer() -> None:
    view = build_user_view(_packet())
    assert view.disclaimer
