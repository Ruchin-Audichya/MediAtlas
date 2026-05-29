"""Unit tests for the Indian brand-catalog CSV ingestion adapter."""

from __future__ import annotations

import csv
import io

from shared.ingestion.sources.indian_brand_csv import (
    iter_rows,
    normalize_dataset,
    normalize_row,
    parse_composition,
)


def test_parse_composition_handles_basic_strength_string() -> None:
    name, strength = parse_composition("Paracetamol (650mg)")
    assert name == "Paracetamol"
    assert strength == "650mg"


def test_parse_composition_collapses_extra_whitespace() -> None:
    name, strength = parse_composition("  Amoxycillin    (500mg)  ")
    assert name == "Amoxycillin"
    assert strength == "500mg"


def test_parse_composition_supports_per_volume_strengths() -> None:
    name, strength = parse_composition("Ambroxol (30mg/5ml)")
    assert name == "Ambroxol"
    assert strength == "30mg/5ml"


def test_parse_composition_returns_none_for_blank_input() -> None:
    assert parse_composition("") == (None, None)
    assert parse_composition(None) == (None, None)


def test_normalize_row_extracts_brand_with_two_compositions() -> None:
    row = {
        "id": "1",
        "name": "Augmentin 625 Duo Tablet",
        "price(₹)": "223.42",
        "Is_discontinued": "False",
        "manufacturer_name": "Glaxo SmithKline Pharmaceuticals Ltd",
        "type": "allopathy",
        "pack_size_label": "strip of 10 tablets",
        "short_composition1": "Amoxycillin  (500mg) ",
        "short_composition2": "Clavulanic Acid (125mg)",
    }
    record = normalize_row(row, source="indian_brand_catalog", source_rank=2)
    assert record is not None
    assert record["name"] == "Augmentin 625 Duo Tablet"
    assert record["canonical_name"] == "augmentin625duotablet"
    assert record["price"] == 223.42
    assert record["is_discontinued"] is False
    assert record["manufacturer"] == "Glaxo SmithKline Pharmaceuticals Ltd"
    assert record["dosage_form"] == "tablet"
    assert {c["ingredient"] for c in record["composition"]} == {"Amoxycillin", "Clavulanic Acid"}
    assert set(record["ingredient_keys"]) == {"amoxycillin", "clavulanic acid"}


def test_normalize_row_drops_rows_without_name_or_composition() -> None:
    row_no_name = {
        "name": "",
        "short_composition1": "Paracetamol (500mg)",
    }
    assert normalize_row(row_no_name, source="x", source_rank=2) is None

    row_no_comp = {
        "name": "Mystery Tablet",
        "short_composition1": "",
        "short_composition2": "",
    }
    assert normalize_row(row_no_comp, source="x", source_rank=2) is None


def test_normalize_dataset_skips_discontinued_when_requested() -> None:
    rows = [
        {
            "name": "Active Tablet",
            "Is_discontinued": "False",
            "short_composition1": "Paracetamol (500mg)",
        },
        {
            "name": "Old Tablet",
            "Is_discontinued": "True",
            "short_composition1": "Paracetamol (500mg)",
        },
    ]
    kept = list(
        normalize_dataset(rows, source="x", source_rank=2, skip_discontinued=True)
    )
    assert len(kept) == 1
    assert kept[0]["name"] == "Active Tablet"


def test_iter_rows_streams_a_csv(tmp_path) -> None:
    csv_path = tmp_path / "tiny.csv"
    csv_path.write_text(
        "name,short_composition1\nDolo 650 Tablet,Paracetamol (650mg)\n",
        encoding="utf-8",
    )
    rows = list(iter_rows(csv_path))
    assert len(rows) == 1
    assert rows[0]["name"] == "Dolo 650 Tablet"
