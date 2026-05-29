"""Unit tests for the drug knowledge graph traversal layer."""

from __future__ import annotations

from shared.intelligence.drug_graph import drug_graph


def test_brand_query_yields_medicine_centered_subgraph() -> None:
    sub = drug_graph.neighbors_for_medicine("Dolo650", depth=1)
    assert sub.anchor.startswith("med:")
    assert sub.confidence > 0.0
    types = {node.type for node in sub.nodes}
    # Direct neighbors should include brand, generic, ingredient, manufacturer,
    # category, side_effect, and warning at minimum.
    expected = {"medicine", "brand", "generic", "active_ingredient", "category", "manufacturer", "side_effect", "warning"}
    missing = expected - types
    assert not missing, f"missing node types: {missing}"


def test_combination_drug_expands_both_components() -> None:
    sub = drug_graph.neighbors_for_medicine("Combiflam", depth=1)
    labels = {node.label for node in sub.nodes if node.type == "active_ingredient"}
    assert {"Ibuprofen", "Paracetamol"} <= labels


def test_depth_two_includes_substitutes_and_interactions() -> None:
    sub = drug_graph.neighbors_for_medicine("Combiflam", depth=2)
    edge_types = {edge.type for edge in sub.edges}
    assert "substitute_of" in edge_types
    assert "interacts_with" in edge_types


def test_unresolved_query_yields_empty_subgraph_with_note() -> None:
    sub = drug_graph.neighbors_for_medicine("qwxzvk", depth=1)
    assert sub.confidence == 0.0
    assert sub.nodes == []
    assert sub.notes


def test_shortest_relationship_finds_path_between_related_medicines() -> None:
    # Combiflam contains Ibuprofen; Ecosprin is Aspirin; both are NSAIDs and
    # share an interaction edge in the dataset.
    path = drug_graph.shortest_relationship("Combiflam", "Ecosprin 75", max_depth=3)
    assert path  # non-empty path


def test_ingredient_query_falls_back_to_ingredient_anchor() -> None:
    sub = drug_graph.neighbors_for_medicine("Paracetamol", depth=1)
    # When the registry resolves Paracetamol to its branded entry it anchors on
    # the medicine; either way confidence should be non-zero and side effects
    # surfaced.
    assert sub.confidence > 0.0
    assert any(node.type == "side_effect" for node in sub.nodes)
