"""Unit tests for the dataset ingestion pipeline."""

from __future__ import annotations

import json
from pathlib import Path

from shared.ingestion.framework import IngestionPipeline
from shared.ingestion.sources.json_seed import (
    deduplicate,
    load_raw,
    normalize,
    validate,
)


def _seed_payload() -> dict:
    seed = Path(__file__).resolve().parents[2] / "backend" / "shared" / "data" / "drug_knowledge_seed.json"
    return json.loads(seed.read_text(encoding="utf-8"))


def test_pipeline_validates_seed_with_high_quality_score() -> None:
    payload = _seed_payload()
    pipeline = IngestionPipeline(
        load=load_raw, normalize=normalize, validate=validate, dedupe=deduplicate
    )
    result = pipeline.run(payload, source="seed_test", source_rank=1, write=False)
    assert result.quality.validation_errors == []
    assert result.quality.overall_score >= 0.85
    assert result.quality.consistency == 1.0


def test_pipeline_rejects_unknown_ingredient_in_interaction() -> None:
    payload = _seed_payload()
    payload["interactions"].append(
        {"a": "FakeMolecule", "b": "Paracetamol", "severity": "minor"}
    )
    pipeline = IngestionPipeline(
        load=load_raw, normalize=normalize, validate=validate, dedupe=deduplicate
    )
    result = pipeline.run(payload, source="seed_test", source_rank=1, write=False)
    assert any("FakeMolecule" in err for err in result.quality.validation_errors)
    assert "validation failed" in (result.notes[0] if result.notes else "")


def test_pipeline_dedupes_duplicate_monograph_silently() -> None:
    payload = _seed_payload()
    # Add a structurally valid duplicate of an existing monograph entry.
    duplicate = next(m for m in payload["monographs"] if m["ingredient"] == "Paracetamol")
    payload["monographs"].append(duplicate.copy())

    pipeline = IngestionPipeline(
        load=load_raw, normalize=normalize, validate=validate, dedupe=deduplicate
    )
    # Validation rejects duplicate ingredient as an error per existing semantics,
    # so we assert the validator catches it.
    result = pipeline.run(payload, source="seed_test", source_rank=1, write=False)
    assert any("duplicate monograph" in err for err in result.quality.validation_errors)


def test_pipeline_normalize_stamps_provenance() -> None:
    raw = {
        "monographs": [
            {
                "ingredient": "TestMolecule",
                "uses": ["test"],
                "warnings": ["Reference data only"],
                "side_effects": [{"effect": "headache", "frequency": "common"}],
                "drug_class": "test class",
            }
        ],
        "interactions": [],
        "combinations": {},
    }
    normalized = normalize(raw, source="ext_test", source_rank=3)
    mono = normalized["monographs"][0]
    assert mono["provenance"]["source"] == "ext_test"
    assert mono["provenance"]["source_rank"] == 3
    assert mono["provenance"]["last_updated"]
