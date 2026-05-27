from shared.intelligence.medicine_registry import medicine_lookup_key, medicine_registry


def test_aliases_resolve_to_dolo650() -> None:
    assert medicine_lookup_key("Dolo") == "dolo650"
    assert medicine_lookup_key("Dolo 650") == "dolo650"
    assert medicine_lookup_key("Dol650") == "dolo650"


def test_typos_resolve_with_confidence() -> None:
    response = medicine_registry.resolve_response("Dollo")
    assert response.resolved_name == "Dolo650"
    assert response.confidence >= 0.80


def test_symptom_search_ranks_fever_medicines() -> None:
    matches = medicine_registry.search("fever", limit=3)
    names = {match.medicine_name for match in matches}
    assert {"Dolo650", "Crocin", "Paracetamol"} & names


def test_generic_search_returns_multiple_brands() -> None:
    matches = medicine_registry.search("Paracetamol", limit=8)
    names = {match.medicine_name for match in matches}
    assert {"Dolo650", "Crocin", "Calpol", "Pacimol"} <= names


def test_semantic_symptom_searches() -> None:
    assert medicine_registry.search("gas problem", limit=1)[0].category == "gastro"
    assert medicine_registry.search("body ache", limit=1)[0].medicine_name in {
        "Combiflam",
        "Dolo650",
        "Paracetamol",
    }
    assert medicine_registry.search("blood sugar", limit=1)[0].category == "diabetes"


def test_substitute_relationships_are_available() -> None:
    assert "Crocin" in medicine_registry.substitutes_for("Dolo650")
    assert "Glycomet GP" in medicine_registry.substitutes_for("Metformin 500")
