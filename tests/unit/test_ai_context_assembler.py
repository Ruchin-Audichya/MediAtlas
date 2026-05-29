"""Unit tests for the AI context packet assembler.

Exercises the composition logic (resolution selection, summary promotion of
interaction risk, fact ordering, and section degradation) without a live Mongo.
"""

from __future__ import annotations

import pytest

from shared.intelligence.ai_context import AIContextAssembler
from shared.intelligence.drug_knowledge import drug_knowledge
from shared.schemas.availability import (
    AvailabilityIntelligenceResponse,
    AvailabilitySummary,
    ForecastSection,
    InventorySection,
    ResolvedMedicine,
    SubstituteSection,
)
from shared.schemas.common import utc_now


def _assembler() -> AIContextAssembler:
    # Bypass __init__ so we don't need a real Mongo handle.
    return AIContextAssembler.__new__(AIContextAssembler)


def _availability(
    *,
    available: bool = True,
    distance: float | None = 1.2,
    pharmacy_name: str | None = "Sharma Pharmacy",
    shortage: float = 0.3,
) -> AvailabilityIntelligenceResponse:
    return AvailabilityIntelligenceResponse(
        generated_at=utc_now(),
        query="Dolo",
        partial=False,
        medicine=ResolvedMedicine(
            query="Dolo",
            resolved_name="Dolo650",
            generic="Paracetamol",
            category="fever",
            confidence=1.0,
            match_reason="alias",
        ),
        summary=AvailabilitySummary(
            available_nearby=available,
            best_pharmacy_id="ph_1",
            best_pharmacy_name=pharmacy_name,
            nearest_distance_km=distance,
            max_stock_nearby=22 if available else 0,
            shortage_risk=shortage,
            recommend_substitutes=not available,
        ),
        inventory=InventorySection(status="ok", total_in_radius=37, items=[]),
        substitutes=SubstituteSection(status="empty"),
        forecast=ForecastSection(status="empty"),
    )


def test_facts_have_identity_and_availability_lines() -> None:
    assembler = _assembler()
    availability = _availability()
    drug = drug_knowledge.info("Dolo650")
    interactions = drug_knowledge.interactions_for(["Dolo650"])

    medicine = assembler._best_resolution(availability, drug)
    summary = assembler._summary(availability, drug, interactions)
    facts = assembler._build_facts("Dolo", medicine, summary, availability, drug, interactions)

    assert any("Dolo650" in fact for fact in facts)
    assert any("nearby" in fact.lower() or "available" in fact.lower() for fact in facts)
    # Disclaimer fact must always be present.
    assert any("reference" in fact.lower() for fact in facts)


def test_summary_promotes_interaction_risk() -> None:
    assembler = _assembler()
    # Combiflam + Ecosprin produces a known moderate interaction.
    availability = _availability(available=True)
    drug = drug_knowledge.info("Combiflam")
    interactions = drug_knowledge.interactions_for(["Combiflam", "Ecosprin 75"])

    summary = assembler._summary(availability, drug, interactions)
    # Even though stock is fine, a moderate-or-worse interaction must flag substitutes.
    assert summary.recommend_substitutes is True


def test_unavailable_query_falls_back_to_drug_resolution() -> None:
    assembler = _assembler()
    drug = drug_knowledge.info("Combiflam")
    medicine = assembler._best_resolution(None, drug)
    assert medicine.resolved_name == "Combiflam"
    assert medicine.generic == "Ibuprofen Paracetamol"


def test_unresolved_query_returns_clear_fact() -> None:
    assembler = _assembler()
    drug = drug_knowledge.info("qwxzvk")
    interactions = drug_knowledge.interactions_for(["qwxzvk"])
    medicine = assembler._best_resolution(None, drug)
    summary = assembler._summary(None, drug, interactions)
    facts = assembler._build_facts("qwxzvk", medicine, summary, None, drug, interactions)

    assert any("Could not confidently identify" in fact for fact in facts)
    assert summary.available_nearby is False


@pytest.mark.asyncio
async def test_assemble_with_unresolved_query_marks_partial_false_but_returns_packet() -> None:
    assembler = _assembler()
    # availability=False so the assembler skips the Mongo-backed call entirely.
    packet = await assembler.assemble(
        query="qwxzvk",
        latitude=None,
        longitude=None,
        city="Mumbai",
        also_taking=[],
        include_availability=False,
        include_drug=True,
        include_interactions=True,
    )
    assert packet.medicine.resolved_name is None
    assert "drug" in packet.meta.sections_included
    assert packet.facts  # facts are always populated
    assert packet.disclaimer
