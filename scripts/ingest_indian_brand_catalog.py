"""Ingest the A-Z Indian medicines CSV into Mongo's ``drug_brands``.

This complements the per-ingredient drug-knowledge dataset rather than
replacing it. After ingestion, ~250k Indian brand names resolve to their
canonical compositions, and the existing monographs in ``drug_knowledge``
provide the clinical facts.

Coverage report at the end shows how many of the dataset's ingredients
already have a monograph in the world model — a direct measure of how much
of the catalog is fully grounded.

Usage:
    python scripts/ingest_indian_brand_catalog.py \
        --path C:\\path\\to\\A_Z_medicines_dataset_of_India.csv \
        --source indian_brand_catalog --source-rank 2 --write
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from shared.ingestion.sources.indian_brand_csv import (  # noqa: E402
    iter_rows,
    normalize_dataset,
    upsert_brands_to_mongo,
)
from shared.intelligence.drug_knowledge import drug_knowledge  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest Indian brand catalog CSV.")
    parser.add_argument("--path", required=True, help="path to the CSV file")
    parser.add_argument("--source", default="indian_brand_catalog")
    parser.add_argument("--source-rank", type=int, default=2)
    parser.add_argument(
        "--skip-discontinued",
        action="store_true",
        help="exclude rows marked Is_discontinued=True",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="cap rows ingested (useful for smoke runs)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="upsert into Mongo (default is a dry run that prints stats only)",
    )
    args = parser.parse_args()

    csv_path = Path(args.path)
    if not csv_path.exists():
        print(f"ingest_error=missing_file path={csv_path}")
        return 1

    rows = iter_rows(csv_path)
    if args.limit is not None:
        rows = (row for index, row in enumerate(rows) if index < args.limit)

    records = normalize_dataset(
        rows,
        source=args.source,
        source_rank=args.source_rank,
        skip_discontinued=args.skip_discontinued,
    )

    if not args.write:
        # Dry run: stream and tally without touching Mongo.
        total = 0
        unique_brands: set[str] = set()
        ingredient_keys: set[str] = set()
        manufacturers: set[str] = set()
        for record in records:
            total += 1
            unique_brands.add(record["canonical_name"])
            ingredient_keys.update(record["ingredient_keys"])
            if record.get("manufacturer"):
                manufacturers.add(record["manufacturer"])
        coverage = _coverage_report(ingredient_keys)
        print("indian_brand_catalog_dry_run=ok")
        print(f"  rows_normalized={total}")
        print(f"  unique_brands={len(unique_brands)}")
        print(f"  unique_ingredients={len(ingredient_keys)}")
        print(f"  unique_manufacturers={len(manufacturers)}")
        print(f"  ingredients_with_monograph={coverage['matched']}/{coverage['total']}")
        print(f"  monograph_coverage_ratio={coverage['ratio']:.4f}")
        if coverage["unmatched_top"]:
            print("  top_unmatched_ingredients:")
            for name in coverage["unmatched_top"][:10]:
                print(f"    - {name}")
        return 0

    written, seen = await upsert_brands_to_mongo(records)
    coverage = _coverage_report(seen)
    print(
        "indian_brand_catalog_ingested "
        f"written={written} unique_ingredients={len(seen)} "
        f"ingredients_with_monograph={coverage['matched']} "
        f"monograph_coverage_ratio={coverage['ratio']:.4f}"
    )
    return 0


def _coverage_report(ingredient_keys: set[str]) -> dict:
    """How many ingested ingredients have a monograph in ``drug_knowledge``."""
    matched_keys: list[str] = []
    unmatched_keys: list[str] = []
    for key in ingredient_keys:
        if drug_knowledge.monograph_for(key) is not None:
            matched_keys.append(key)
        else:
            unmatched_keys.append(key)
    total = len(ingredient_keys) or 1
    return {
        "total": len(ingredient_keys),
        "matched": len(matched_keys),
        "ratio": len(matched_keys) / total,
        "unmatched_top": sorted(unmatched_keys)[:50],
    }


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
