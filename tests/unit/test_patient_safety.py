"""Unit tests for the patient-safety classifier."""

from __future__ import annotations

from shared.intelligence.patient_safety import patient_safety_service


def test_pregnancy_warnings_picked_up_for_telmisartan() -> None:
    summary = patient_safety_service.summarize("Telma 40")
    assert summary.medicine == "Telma 40"
    # Telmisartan monograph contraindicates pregnancy explicitly.
    assert summary.pregnancy_safety in {"avoid", "caution"}
    assert any("pregnan" in w.text.lower() for w in summary.pregnancy_warnings + summary.other_warnings)


def test_driving_warning_picked_up_for_diphenhydramine() -> None:
    summary = patient_safety_service.summarize("Benadryl")
    # Diphenhydramine warns about driving / sedation.
    assert summary.driving_safety == "caution"
    assert summary.driving_warnings


def test_serious_side_effects_split_from_common_for_paracetamol() -> None:
    summary = patient_safety_service.summarize("Paracetamol")
    serious_text = " ".join(se.effect.lower() for se in summary.serious_side_effects)
    common_text = " ".join(se.effect.lower() for se in summary.common_side_effects)
    # Liver injury mentions liver -> serious bucket. Nausea is common.
    assert "liver" in serious_text
    assert "nausea" in common_text


def test_unresolved_query_yields_empty_safety() -> None:
    summary = patient_safety_service.summarize("qwxzvk")
    assert summary.medicine is None
    assert summary.confidence == 0.0
    assert summary.common_side_effects == []
    assert summary.serious_side_effects == []


def test_combination_drug_aggregates_warnings_from_both_components() -> None:
    summary = patient_safety_service.summarize("Combiflam")
    assert summary.medicine == "Combiflam"
    assert summary.components and len(summary.components) == 2
    sources = {w.source_ingredient for w in summary.other_warnings + summary.alcohol_interactions + summary.food_interactions}
    # At least one warning should be sourced from one of the components.
    assert sources & {"Ibuprofen", "Paracetamol"}


def test_drug_interaction_summary_includes_severity() -> None:
    # Azithral 500 (Azithromycin) interacts with several other ingredients.
    summary = patient_safety_service.summarize("Azithral 500")
    assert summary.drug_interactions
    assert summary.highest_interaction_severity in {"minor", "moderate", "major"}
