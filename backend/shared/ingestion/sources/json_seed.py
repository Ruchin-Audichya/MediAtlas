"""Concrete pipeline stages for the bundled JSON drug-knowledge dataset.

Wires the generic ``IngestionPipeline`` to the on-disk JSON seed (and any
external dataset that conforms to the same shape: ``monographs``,
``interactions``, ``combinations``).

These stages preserve the existing CLI behavior in
``scripts/ingest_drug_knowledge.py``: the script can now delegate its work
to this pipeline rather than implementing it inline, and the pipeline can be
reused programmatically by a future operator UI.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


VALID_SEVERITY = {"minor", "moderate", "major"}
VALID_FREQUENCY = {"common", "uncommon", "rare", "unknown"}


def load_raw(payload: Any) -> dict[str, Any]:
    """Accept either an already-parsed dict, a JSON string, or a path."""
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, (str, Path)):
        path = Path(payload)
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        # Treat the string as raw JSON.
        return json.loads(str(payload))
    raise TypeError(f"unsupported payload type: {type(payload)!r}")


def normalize(raw: dict[str, Any], source: str, source_rank: int) -> dict[str, Any]:
    """Stamp provenance and coerce monographs/interactions to expected shape.

    No content is invented or rewritten; we only fill ``provenance`` when the
    source omitted it, lowercase frequency/severity tags, and trim whitespace.
    """
    now_iso = datetime.now(UTC).isoformat()
    out: dict[str, Any] = {
        "schema_version": int(raw.get("schema_version", 1)),
        "source": source,
        "source_rank": source_rank,
        "monographs": [],
        "interactions": [],
        "combinations": {key: list(values) for key, values in (raw.get("combinations") or {}).items()},
    }

    for mono in raw.get("monographs", []) or []:
        cleaned = dict(mono)
        cleaned["ingredient"] = str(cleaned.get("ingredient", "")).strip()
        if not cleaned["ingredient"]:
            continue
        cleaned.setdefault("aliases", [])
        cleaned.setdefault("uses", [])
        cleaned.setdefault("side_effects", [])
        cleaned.setdefault("contraindications", [])
        cleaned.setdefault("warnings", [])
        cleaned.setdefault("dosage_forms", [])
        cleaned["prescription_required"] = bool(cleaned.get("prescription_required", False))
        for effect in cleaned["side_effects"]:
            if "frequency" in effect:
                effect["frequency"] = str(effect["frequency"]).lower()
        cleaned["provenance"] = cleaned.get("provenance") or {}
        cleaned["provenance"].setdefault("source", source)
        cleaned["provenance"].setdefault("source_rank", source_rank)
        cleaned["provenance"].setdefault("last_updated", now_iso)
        out["monographs"].append(cleaned)

    for itx in raw.get("interactions", []) or []:
        cleaned = dict(itx)
        cleaned["a"] = str(cleaned.get("a", "")).strip()
        cleaned["b"] = str(cleaned.get("b", "")).strip()
        cleaned["severity"] = str(cleaned.get("severity", "")).lower()
        cleaned["provenance"] = cleaned.get("provenance") or {}
        cleaned["provenance"].setdefault("source", source)
        cleaned["provenance"].setdefault("source_rank", source_rank)
        cleaned["provenance"].setdefault("last_updated", now_iso)
        out["interactions"].append(cleaned)

    return out


def validate(payload: dict[str, Any]) -> list[str]:
    """Hard validation. Mirrors the existing script's checks plus a few more.

    Returns a list of error strings; an empty list means the dataset is valid.
    """
    errors: list[str] = []
    monos = payload.get("monographs", [])
    interactions = payload.get("interactions", [])
    combinations = payload.get("combinations", {})

    # Schema-shape checks.
    seen_keys: dict[str, int] = {}
    for mono in monos:
        ingredient = mono.get("ingredient")
        if not ingredient:
            errors.append("monograph missing 'ingredient'")
            continue
        seen_keys[ingredient] = seen_keys.get(ingredient, 0) + 1
        for effect in mono.get("side_effects", []):
            freq = effect.get("frequency", "unknown")
            if freq not in VALID_FREQUENCY:
                errors.append(f"{ingredient}: bad frequency '{freq}'")

    for ingredient, count in seen_keys.items():
        if count > 1:
            errors.append(f"duplicate monograph ingredient: {ingredient}")

    known = set(seen_keys)

    for combo, comps in combinations.items():
        if not comps:
            errors.append(f"combination '{combo}' has no components")
            continue
        for comp in comps:
            if comp not in known:
                errors.append(
                    f"combination '{combo}' component '{comp}' has no monograph"
                )

    for itx in interactions:
        a = itx.get("a")
        b = itx.get("b")
        sev = itx.get("severity")
        if sev not in VALID_SEVERITY:
            errors.append(f"interaction {a}/{b}: bad severity '{sev}'")
        if a == b:
            errors.append(f"self-interaction not allowed: {a}")
        for ing in (a, b):
            if ing not in known:
                errors.append(f"interaction references unknown ingredient: {ing}")

    return errors


def deduplicate(payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Dedupe monographs by ingredient and interactions by ordered pair.

    The first record for a given key wins. Subsequent duplicates are dropped
    and counted in the result.
    """
    duplicates = 0
    monos: list[dict[str, Any]] = []
    seen_mono: set[str] = set()
    for mono in payload.get("monographs", []):
        key = mono.get("ingredient")
        if not key or key in seen_mono:
            duplicates += 1
            continue
        seen_mono.add(key)
        monos.append(mono)

    interactions: list[dict[str, Any]] = []
    seen_itx: set[frozenset[str]] = set()
    for itx in payload.get("interactions", []):
        key = frozenset({itx.get("a"), itx.get("b")})
        if None in key or key in seen_itx:
            duplicates += 1
            continue
        seen_itx.add(key)
        interactions.append(itx)

    return (
        {**payload, "monographs": monos, "interactions": interactions},
        duplicates,
    )


async def upsert_to_mongo(payload: dict[str, Any]) -> tuple[int, int, int]:
    """Idempotent upsert of monographs, interactions, and combinations.

    Higher ``source_rank`` wins on collision. Returns ``(monographs,
    interactions, combinations)`` counts. Lazily imports motor so callers
    that only want validation don't pull a Mongo dependency.
    """
    from pymongo import ReplaceOne, UpdateOne

    from shared.db.mongo import mongo_manager

    mongo_manager.connect()
    db = mongo_manager.db
    source = payload["source"]
    source_rank = int(payload["source_rank"])
    now = datetime.now(UTC).isoformat()

    mono_ops: list = []
    for mono in payload["monographs"]:
        doc = dict(mono)
        doc["_id"] = mono["ingredient"]
        doc["provenance"] = {
            "source": source,
            "source_rank": source_rank,
            "last_updated": now,
        }
        # Higher source_rank wins: only replace when incoming rank >= existing.
        existing = await db.drug_knowledge.find_one(
            {"_id": mono["ingredient"]}, {"provenance.source_rank": 1}
        )
        if existing and existing.get("provenance", {}).get("source_rank", 0) > source_rank:
            continue
        mono_ops.append(ReplaceOne({"_id": mono["ingredient"]}, doc, upsert=True))

    itx_ops: list = []
    for itx in payload["interactions"]:
        key = ":".join(sorted([itx["a"], itx["b"]]))
        doc = dict(itx)
        doc["_id"] = key
        doc["pair"] = sorted([itx["a"], itx["b"]])
        doc["provenance"] = {
            "source": source,
            "source_rank": source_rank,
            "last_updated": now,
        }
        existing = await db.drug_interactions.find_one(
            {"_id": key}, {"provenance.source_rank": 1}
        )
        if existing and existing.get("provenance", {}).get("source_rank", 0) > source_rank:
            continue
        itx_ops.append(UpdateOne({"_id": key}, {"$set": doc}, upsert=True))

    combo_ops: list = []
    for combo, comps in payload.get("combinations", {}).items():
        combo_ops.append(
            UpdateOne(
                {"_id": combo},
                {
                    "$set": {
                        "components": list(comps),
                        "provenance": {
                            "source": source,
                            "source_rank": source_rank,
                            "last_updated": now,
                        },
                    }
                },
                upsert=True,
            )
        )

    await db.drug_knowledge.create_index("ingredient", name="drug_knowledge_ingredient_idx")
    await db.drug_interactions.create_index("pair", name="drug_interactions_pair_idx")
    await db.drug_combinations.create_index("components", name="drug_combinations_components_idx")
    if mono_ops:
        await db.drug_knowledge.bulk_write(mono_ops, ordered=False)
    if itx_ops:
        await db.drug_interactions.bulk_write(itx_ops, ordered=False)
    if combo_ops:
        await db.drug_combinations.bulk_write(combo_ops, ordered=False)
    return len(mono_ops), len(itx_ops), len(combo_ops)
