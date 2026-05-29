"""Validate and ingest a drug-knowledge dataset into MongoDB.

Thin CLI wrapper over the generic ingestion pipeline in
``shared.ingestion.framework``. The pipeline exposes:

  load -> normalize -> validate -> deduplicate -> quality-score -> upsert

Two source shapes are supported out of the box:

  1. **JSON** (default) — same shape as ``backend/shared/data/drug_knowledge_seed.json``.
  2. **CSV** (``--format csv``) — per-ingredient monograph rows; optional
     ``--interactions-csv`` for pairwise interactions. Use this for the
     hand-authored Indian top-ingredients monograph CSV.

Higher ``--source-rank`` always wins on collision, so a curated CSV (rank 2)
can safely augment the bundled seed (rank 1), and a licensed source (rank 3+)
can later override both.

Usage:
    # Validate and ingest the bundled JSON seed.
    python scripts/ingest_drug_knowledge.py
    python scripts/ingest_drug_knowledge.py --write

    # Validate and ingest the Indian top-ingredients CSV at rank 2.
    python scripts/ingest_drug_knowledge.py \
        --format csv \
        --path backend/shared/data/drug_knowledge_indian_top.csv \
        --source indian_top_monographs --source-rank 2 --write

    # Same, plus a separate interactions CSV.
    python scripts/ingest_drug_knowledge.py \
        --format csv \
        --path backend/shared/data/drug_knowledge_indian_top.csv \
        --interactions-csv backend/shared/data/indian_interactions.csv \
        --source indian_top_monographs --source-rank 2 --write
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from shared.ingestion.framework import IngestionPipeline  # noqa: E402
from shared.ingestion.sources.json_seed import (  # noqa: E402
    deduplicate,
    load_raw,
    normalize,
    upsert_to_mongo,
    validate,
)
from shared.ingestion.sources.monograph_csv import payload_from_csvs  # noqa: E402
from shared.intelligence.drug_knowledge import SEED_PATH  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate and ingest drug knowledge.")
    parser.add_argument("--path", default=str(SEED_PATH), help="path to dataset (JSON or CSV)")
    parser.add_argument(
        "--format",
        choices=("json", "csv"),
        default="json",
        help="dataset format on disk (default: json)",
    )
    parser.add_argument(
        "--interactions-csv",
        default=None,
        help="optional companion CSV of pairwise interactions (csv format only)",
    )
    parser.add_argument(
        "--source",
        default=None,
        help="source label (default: read from dataset, fallback 'seed_reference')",
    )
    parser.add_argument(
        "--source-rank",
        type=int,
        default=None,
        help="source rank (default: read from dataset, fallback 1)",
    )
    parser.add_argument("--write", action="store_true", help="upsert into MongoDB")
    args = parser.parse_args()

    if args.format == "csv":
        raw = payload_from_csvs(
            args.path,
            interaction_csv=args.interactions_csv,
        )
        default_source = "csv_dataset"
    else:
        raw = load_raw(args.path)
        default_source = raw.get("source", "seed_reference")

    source = args.source or default_source
    source_rank = (
        args.source_rank
        if args.source_rank is not None
        else int(raw.get("source_rank", 1))
    )

    # ``upsert_to_mongo`` is async; the pipeline expects a sync upsert
    # callable, so adapt at the boundary with ``asyncio.run`` and only when
    # ``--write`` is set.
    def _sync_upsert(payload: dict) -> tuple[int, int, int]:
        return asyncio.run(upsert_to_mongo(payload))

    pipeline = IngestionPipeline(
        load=load_raw,
        normalize=normalize,
        validate=validate,
        dedupe=deduplicate,
        upsert=_sync_upsert if args.write else None,
    )
    result = pipeline.run(raw, source=source, source_rank=source_rank, write=args.write)

    quality = result.quality
    if quality.validation_errors:
        for error in quality.validation_errors:
            print(f"validation_error={error}")
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 1

    print(
        "drug_knowledge_validation=ok "
        f"monographs={quality.total_normalized} "
        f"duplicates_removed={quality.duplicates_removed} "
        f"completeness={quality.completeness} "
        f"consistency={quality.consistency} "
        f"overall={quality.overall_score}"
    )

    if args.write:
        print(
            "drug_knowledge_ingested "
            f"monographs={result.monographs_written} "
            f"interactions={result.interactions_written} "
            f"combinations={result.combinations_written}"
        )
    for note in result.notes:
        print(f"note={note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
