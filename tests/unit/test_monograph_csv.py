"""Unit tests for the monograph CSV ingestion adapter."""

from __future__ import annotations

from pathlib import Path

from shared.ingestion.sources.json_seed import deduplicate, normalize, validate
from shared.ingestion.sources.monograph_csv import (
    load_monograph_csv,
    merge_payloads,
    payload_from_csvs,
)
from shared.intelligence.drug_knowledge import SEED_PATH

INDIAN_TOP_CSV = (
    Path(__file__).resolve().parents[2]
    / "backend"
    / "shared"
    / "data"
    / "drug_knowledge_indian_top.csv"
)


def test_indian_top_csv_loads_into_well_formed_monographs() -> None:
    monographs = load_monograph_csv(INDIAN_TOP_CSV)
    assert len(monographs) >= 40, "expected at least 40 hand-authored monographs"
    by_name = {m["ingredient"]: m for m in monographs}

    # Spot-check three high-volume picks across different therapeutic classes.
    paracetamol_neighbors = {"Aceclofenac", "Domperidone", "Cefixime"}
    assert paracetamol_neighbors <= set(by_name)

    aceclofenac = by_name["Aceclofenac"]
    assert aceclofenac["drug_class"] == "NSAID"
    assert "pain" in aceclofenac["uses"]
    assert {se["effect"] for se in aceclofenac["side_effects"]} >= {"acidity", "nausea"}
    assert aceclofenac["prescription_required"] is True


def test_indian_top_csv_validates_via_pipeline_stages() -> None:
    payload = payload_from_csvs(INDIAN_TOP_CSV)
    normalized = normalize(payload, source="indian_top_test", source_rank=2)
    assert validate(normalized) == []
    deduped, dup_count = deduplicate(normalized)
    assert dup_count == 0
    assert len(deduped["monographs"]) == len(payload["monographs"])


def test_merge_with_bundled_seed_grows_monograph_count() -> None:
    seed_payload = {"monographs": [], "interactions": [], "combinations": {}}
    # Build a tiny seed-shaped payload from disk so the test stays hermetic.
    import json

    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    seed_payload["monographs"] = seed["monographs"]

    csv_payload = payload_from_csvs(INDIAN_TOP_CSV)
    merged = merge_payloads(seed_payload, csv_payload)
    # Every seed ingredient stays; every new CSV ingredient adds, with overlaps deduped.
    seed_ingredients = {m["ingredient"] for m in seed_payload["monographs"]}
    csv_ingredients = {m["ingredient"] for m in csv_payload["monographs"]}
    merged_ingredients = {m["ingredient"] for m in merged["monographs"]}
    assert merged_ingredients == seed_ingredients | csv_ingredients


def test_csv_skips_blank_ingredient_rows(tmp_path) -> None:
    csv_path = tmp_path / "tiny.csv"
    csv_path.write_text(
        "ingredient,drug_class,side_effects\n"
        "MoleculeA,classA,nausea:common\n"
        ",classB,headache:rare\n",  # blank ingredient -> dropped
        encoding="utf-8",
    )
    monographs = load_monograph_csv(csv_path)
    assert len(monographs) == 1
    assert monographs[0]["ingredient"] == "MoleculeA"
