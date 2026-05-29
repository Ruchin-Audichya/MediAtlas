"""Unit tests for the AI-ready fact generator."""

from __future__ import annotations

from shared.intelligence.fact_generator import fact_generator


def test_fact_sheet_for_known_medicine_has_categories() -> None:
    sheet = fact_generator.generate("Dolo650", max_facts=12)
    assert sheet.medicine == "Dolo650"
    categories = {fact.category for fact in sheet.facts}
    assert "identity" in categories
    assert "use" in categories
    # Paracetamol monograph carries warnings.
    assert "warning" in categories


def test_fact_sheet_combination_drug_facts_carry_per_component_provenance() -> None:
    sheet = fact_generator.generate("Combiflam", max_facts=20)
    sources = {fact.source_ingredient for fact in sheet.facts if fact.source_ingredient}
    # At least one of Ibuprofen or Paracetamol should ground a fact.
    assert sources & {"Ibuprofen", "Paracetamol"}


def test_unresolved_query_returns_a_single_identity_fact() -> None:
    sheet = fact_generator.generate("qwxzvk")
    assert sheet.medicine is None
    assert len(sheet.facts) == 1
    assert sheet.facts[0].category == "identity"


def test_max_facts_is_respected() -> None:
    sheet = fact_generator.generate("Dolo650", max_facts=3)
    assert len(sheet.facts) <= 3


def test_serious_side_effects_get_their_own_fact() -> None:
    sheet = fact_generator.generate("Atorva 10", max_facts=20)
    categories = [fact.category for fact in sheet.facts]
    # Atorvastatin's monograph mentions rhabdomyolysis (serious keyword).
    assert "serious_side_effect" in categories
