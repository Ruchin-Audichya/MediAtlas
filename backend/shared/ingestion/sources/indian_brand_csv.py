"""Ingestion adapter for the A-Z Indian medicines CSV.

Expected columns (flexible — case-insensitive, missing columns tolerated):

    id, name, price(₹), Is_discontinued, manufacturer_name, type,
    pack_size_label, short_composition1, short_composition2, ...

Each composition cell looks like ``"Paracetamol  (650mg)"`` or
``"Ambroxol (30mg/5ml)"``. The ``parse_composition`` helper handles both
formats and the noisy whitespace seen in the real dataset.

This adapter produces ``BrandRecord``-shaped dicts. It does **not** invent
clinical facts — those continue to come from the per-ingredient monographs
in ``drug_knowledge``. Brands and monographs are joined at query time by
ingredient key (lower-cased ingredient name).
"""

from __future__ import annotations

import csv
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from shared.intelligence.medicine_registry import normalize_text


_COMP_PATTERN = re.compile(r"^(?P<name>.+?)\s*\((?P<strength>[^)]+)\)\s*$")
# Header matchers (case-insensitive, tolerant of small naming differences).
_NAME_KEYS = ("name", "medicine_name", "brand_name")
_PRICE_KEYS = ("price(\u20b9)", "price", "mrp", "cost")
_DISCONT_KEYS = ("is_discontinued", "discontinued")
_MFR_KEYS = ("manufacturer_name", "manufacturer", "company")
_TYPE_KEYS = ("type", "medicine_type", "system")
_PACK_KEYS = ("pack_size_label", "pack_size", "pack")
_COMP_PREFIXES = ("short_composition", "composition", "salt")
_ID_KEYS = ("id", "sku", "medicine_id")


def _first_present(row: dict, keys: Iterable[str]) -> str | None:
    for key in keys:
        for actual_key in row:
            if actual_key.lower() == key.lower():
                value = row[actual_key]
                if value is None:
                    continue
                value = str(value).strip()
                if value and value.lower() not in {"nan", "none", ""}:
                    return value
    return None


def parse_composition(value: str | None) -> tuple[str | None, str | None]:
    """Parse one composition cell into ``(ingredient, strength)``.

    Returns ``(None, None)`` for empty / unparseable cells. Whitespace is
    collapsed; the strength substring is preserved verbatim. Tolerates
    ``None``, ``NaN`` (pandas), and arbitrary non-string scalars.
    """
    if value is None:
        return None, None
    if not isinstance(value, str):
        # pandas hands us float('nan') for missing CSV cells; treat any
        # non-string as empty rather than crashing.
        return None, None
    cleaned = re.sub(r"\s+", " ", value.strip())
    if not cleaned:
        return None, None
    match = _COMP_PATTERN.match(cleaned)
    if match:
        return match.group("name").strip(), match.group("strength").strip()
    # Composition without strength (rare).
    return cleaned, None


def _extract_compositions(row: dict) -> list[dict]:
    out: list[dict] = []
    for key in row:
        if any(key.lower().startswith(prefix) for prefix in _COMP_PREFIXES):
            ingredient, strength = parse_composition(row[key])
            if ingredient:
                out.append({"ingredient": ingredient, "strength": strength})
    return out


def _infer_dosage_form(name: str, pack_size: str | None) -> str | None:
    """Cheap dosage-form classifier from the brand name + pack label."""
    haystack = " ".join(filter(None, [name, pack_size or ""])).lower()
    for token, form in (
        ("tablet", "tablet"),
        ("capsule", "capsule"),
        ("syrup", "syrup"),
        ("suspension", "suspension"),
        ("injection", "injection"),
        ("inhaler", "inhaler"),
        ("cream", "cream"),
        ("ointment", "ointment"),
        ("gel", "gel"),
        ("drop", "drops"),
        ("spray", "spray"),
        ("powder", "powder"),
        ("sachet", "sachet"),
    ):
        if token in haystack:
            return form
    return None


def _coerce_price(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(str(value).replace("\u20b9", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _coerce_bool(value: str | None) -> bool:
    if value is None:
        return False
    text = str(value).strip().lower()
    return text in {"true", "yes", "1", "y"}


def iter_rows(path: Path | str, encoding: str = "utf-8") -> Iterator[dict[str, str]]:
    """Stream a CSV row-by-row so we never load 250k rows into memory."""
    csv_path = Path(path)
    with csv_path.open(encoding=encoding, newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            yield row


def normalize_row(row: dict, *, source: str, source_rank: int) -> dict | None:
    """Convert a single CSV row into a ``BrandRecord``-shaped dict.

    Returns ``None`` when the row is unusable (missing name or composition).
    """
    name = _first_present(row, _NAME_KEYS)
    if not name:
        return None
    composition = _extract_compositions(row)
    if not composition:
        return None

    canonical = normalize_text(name)
    if not canonical:
        return None

    record = {
        "brand_id": _first_present(row, _ID_KEYS) or canonical,
        "name": name,
        "canonical_name": canonical,
        "manufacturer": _first_present(row, _MFR_KEYS),
        "type": (_first_present(row, _TYPE_KEYS) or "allopathy").lower(),
        "pack_size": _first_present(row, _PACK_KEYS),
        "price": _coerce_price(_first_present(row, _PRICE_KEYS)),
        "currency": "INR",
        "is_discontinued": _coerce_bool(_first_present(row, _DISCONT_KEYS)),
        "composition": composition,
        "ingredient_keys": sorted({c["ingredient"].lower() for c in composition if c["ingredient"]}),
        "source": source,
        "source_rank": source_rank,
        "last_updated": datetime.now(UTC).isoformat(),
    }
    record["dosage_form"] = _infer_dosage_form(name, record["pack_size"])
    return record


def normalize_dataset(
    rows: Iterable[dict],
    *,
    source: str = "indian_brand_catalog",
    source_rank: int = 2,
    skip_discontinued: bool = False,
) -> Iterator[dict]:
    """Stream-normalize an iterable of CSV rows into brand records."""
    for row in rows:
        record = normalize_row(row, source=source, source_rank=source_rank)
        if record is None:
            continue
        if skip_discontinued and record["is_discontinued"]:
            continue
        yield record


async def upsert_brands_to_mongo(
    records: Iterable[dict],
    *,
    batch_size: int = 1000,
) -> tuple[int, set[str]]:
    """Idempotent batched upsert of brand records.

    Returns ``(written_count, unique_ingredient_keys_seen)`` so the caller can
    report dataset coverage. Higher ``source_rank`` wins on collision (same
    convention as the drug-knowledge ingestion).
    """
    from pymongo import UpdateOne

    from shared.db.mongo import mongo_manager

    mongo_manager.connect()
    db = mongo_manager.db

    await db.drug_brands.create_index(
        "canonical_name", unique=True, name="brands_canonical_uidx"
    )
    await db.drug_brands.create_index("ingredient_keys", name="brands_ingredient_idx")
    await db.drug_brands.create_index("manufacturer", name="brands_manufacturer_idx")

    batch: list = []
    written = 0
    seen_ingredients: set[str] = set()

    async def flush() -> int:
        if not batch:
            return 0
        result = await db.drug_brands.bulk_write(batch, ordered=False)
        return (result.upserted_count or 0) + (result.modified_count or 0)

    for record in records:
        # Higher source_rank wins on collision.
        existing = await db.drug_brands.find_one(
            {"canonical_name": record["canonical_name"]}, {"source_rank": 1}
        )
        if existing and int(existing.get("source_rank", 0)) > int(record["source_rank"]):
            continue
        seen_ingredients.update(record.get("ingredient_keys", []))
        batch.append(
            UpdateOne(
                {"canonical_name": record["canonical_name"]},
                {"$set": record},
                upsert=True,
            )
        )
        if len(batch) >= batch_size:
            written += await flush()
            batch.clear()

    written += await flush()
    return written, seen_ingredients
