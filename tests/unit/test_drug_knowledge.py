"""Unit tests for the drug knowledge base and interaction engine."""

from __future__ import annotations

from shared.intelligence.drug_knowledge import drug_knowledge


def test_brand_resolves_to_ingredient_monograph() -> None:
    info = drug_knowledge.info("Dolo650")
    assert info.resolved_name == "Dolo650"
    assert info.active_ingredient == "Paracetamol"
    assert info.is_combination is False
    effects = {se.effect for se in info.side_effects}
    assert "nausea" in effects
    assert any("liver" in w.lower() or "dose" in w.lower() for w in info.warnings)


def test_typo_resolves_for_drug_info() -> None:
    info = drug_knowledge.info("Dol650")
    assert info.active_ingredient == "Paracetamol"
    assert info.confidence >= 0.62


def test_combination_drug_merges_components() -> None:
    info = drug_knowledge.info("Combiflam")  # Ibuprofen + Paracetamol
    assert info.is_combination is True
    assert set(info.components) == {"Ibuprofen", "Paracetamol"}
    # Should include drug classes from both components.
    assert any("NSAID" in c for c in info.drug_classes)
    assert len(info.monographs) == 2


def test_ingredient_name_direct_lookup() -> None:
    info = drug_knowledge.info("Paracetamol")
    assert info.active_ingredient == "Paracetamol"
    assert info.brands  # brands inherit from the generic


def test_unresolved_drug_returns_empty() -> None:
    info = drug_knowledge.info("qwxzvk")
    assert info.resolved_name is None
    assert info.confidence == 0.0
    assert info.side_effects == []


def test_interactions_detected_between_nsaid_and_aspirin() -> None:
    report = drug_knowledge.interactions_for(["Combiflam", "Ecosprin 75"])
    # Combiflam contains Ibuprofen; Ecosprin is Aspirin -> known interaction.
    assert report.interaction_count >= 1
    assert report.highest_severity in {"moderate", "major"}
    pairs = {(p.ingredient_a, p.ingredient_b) for p in report.interactions}
    flat = {frozenset(p) for p in pairs}
    assert frozenset({"Ibuprofen", "Aspirin"}) in flat


def test_major_interaction_surfaces_first() -> None:
    # Azithromycin + Pantocid DSR (contains Domperidone) -> major QT interaction.
    report = drug_knowledge.interactions_for(["Azithral 500", "Pantocid DSR"])
    assert report.interaction_count >= 1
    assert report.highest_severity == "major"
    assert report.interactions[0].severity == "major"


def test_no_interaction_returns_empty_report() -> None:
    report = drug_knowledge.interactions_for(["Shelcal 500", "Zincovit"])
    assert report.interaction_count == 0
    assert report.highest_severity is None


def test_unresolved_medicines_listed() -> None:
    report = drug_knowledge.interactions_for(["Dolo650", "qwxzvk"])
    assert "qwxzvk" in report.unresolved
    assert report.resolved["Dolo650"] == "Dolo650"


def test_interacts_with_listed_in_info() -> None:
    info = drug_knowledge.info("Ecosprin 75")  # Aspirin
    assert "Ibuprofen" in info.interacts_with or "Diclofenac" in info.interacts_with
