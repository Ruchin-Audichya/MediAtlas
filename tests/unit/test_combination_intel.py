"""Unit tests for the combination drug intelligence layer."""

from __future__ import annotations

from shared.intelligence.combination_intel import combination_intel


def test_combination_drug_lists_all_components() -> None:
    profile = combination_intel.profile("Combiflam")
    assert profile.is_combination is True
    assert {c.ingredient for c in profile.contributions} == {"Ibuprofen", "Paracetamol"}


def test_propagated_interactions_ordered_by_severity() -> None:
    profile = combination_intel.profile("Combiflam")
    # Ibuprofen has interactions with Aspirin, Diclofenac, Telmisartan.
    if profile.propagated_interactions:
        severities = [p.severity for p in profile.propagated_interactions]
        rank = {"major": 3, "moderate": 2, "minor": 1}
        assert severities == sorted(severities, key=lambda s: rank[s], reverse=True)


def test_single_ingredient_drug_returns_one_contribution() -> None:
    profile = combination_intel.profile("Dolo650")
    assert profile.is_combination is False
    assert len(profile.contributions) == 1
    assert profile.contributions[0].ingredient == "Paracetamol"


def test_unresolved_query_returns_empty_profile() -> None:
    profile = combination_intel.profile("qwxzvk")
    assert profile.is_combination is False
    assert profile.contributions == []
    assert profile.notes == "medicine not resolved"
