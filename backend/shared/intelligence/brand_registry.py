"""Brand registry — bridges large brand catalogs into the world model.

The medicine catalog in ``shared.models.medicine`` is small (42 curated
brands). When a large Indian brand dataset is ingested via
``shared.ingestion.sources.indian_brand_csv``, it lands in Mongo's
``drug_brands`` collection and this service makes it queryable alongside
the curated catalog.

Resolution flow for a brand query:

  1. Try the curated ``MedicineRegistry`` (typo-tolerant, fast, in-memory).
  2. If unresolved or low confidence, look up the brand in Mongo by
     ``canonical_name`` exact / prefix match.
  3. From the matched brand, project to the underlying ingredient(s) and
     reuse the existing monographs for facts.

Step 2 is async because Mongo is async; step 1 is in-process. The service
gracefully returns "not found" if Mongo is unavailable, so the platform
keeps working even before the dataset has been ingested.
"""

from __future__ import annotations

import logging
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.intelligence.medicine_registry import medicine_registry, normalize_text
from shared.schemas.brand import BrandIngredient, BrandRecord, BrandResolveResponse

logger = logging.getLogger(__name__)


def _doc_to_brand(doc: dict) -> BrandRecord:
    composition = [
        BrandIngredient(
            ingredient=str(c["ingredient"]),
            strength=c.get("strength"),
        )
        for c in doc.get("composition", [])
        if c.get("ingredient")
    ]
    return BrandRecord(
        brand_id=str(doc.get("brand_id") or doc.get("_id") or doc["canonical_name"]),
        name=str(doc["name"]),
        canonical_name=str(doc["canonical_name"]),
        manufacturer=doc.get("manufacturer"),
        type=doc.get("type"),
        dosage_form=doc.get("dosage_form"),
        pack_size=doc.get("pack_size"),
        price=doc.get("price"),
        currency=doc.get("currency") or "INR",
        is_discontinued=bool(doc.get("is_discontinued", False)),
        composition=composition,
        ingredient_keys=list(doc.get("ingredient_keys", [])),
        source=doc.get("source") or "indian_brand_catalog",
        source_rank=int(doc.get("source_rank") or 2),
        last_updated=doc.get("last_updated"),
    )


class BrandRegistryService:
    """Mongo-backed lookup over the ingested brand catalog."""

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.db = db

    async def search(self, query: str, *, limit: int = 10) -> BrandResolveResponse:
        canonical = normalize_text(query)
        if not canonical:
            return BrandResolveResponse(query=query, matches=[], confidence=0.0)

        matches: list[BrandRecord] = []
        confidence = 0.0
        try:
            # Exact canonical match first — cheapest and most precise.
            doc = await self.db.drug_brands.find_one({"canonical_name": canonical})
            if doc is not None:
                matches.append(_doc_to_brand(doc))
                confidence = 0.95

            if len(matches) < limit:
                # Prefix match — surfaces "Augmentin 625" when user types
                # "Augmentin", and "Dolo 650 Tablet" when user types "dolo".
                prefix_cursor = (
                    self.db.drug_brands.find(
                        {
                            "canonical_name": {
                                "$regex": f"^{canonical}",
                                "$options": "i",
                            }
                        }
                    )
                    .limit(limit * 2)
                )
                async for prefix_doc in prefix_cursor:
                    candidate = _doc_to_brand(prefix_doc)
                    if any(m.canonical_name == candidate.canonical_name for m in matches):
                        continue
                    matches.append(candidate)
                    confidence = max(confidence, 0.80)
                    if len(matches) >= limit:
                        break
        except Exception:  # noqa: BLE001
            logger.exception("brand_registry_search_failed", extra={"query": query})
            return BrandResolveResponse(query=query, matches=[], confidence=0.0)

        # Resolve the union of ingredient keys across the matches so a caller
        # can immediately fetch monographs without re-querying.
        resolved: list[str] = []
        for brand in matches:
            for key in brand.ingredient_keys:
                if key not in resolved:
                    resolved.append(key)

        return BrandResolveResponse(
            query=query,
            matches=matches[:limit],
            resolved_ingredients=resolved,
            confidence=confidence,
        )

    async def by_ingredient(self, ingredient: str, *, limit: int = 25) -> list[BrandRecord]:
        """All brands that contain ``ingredient`` as one of their molecules."""
        if not ingredient:
            return []
        try:
            cursor = self.db.drug_brands.find(
                {"ingredient_keys": ingredient.lower().strip()}
            ).limit(limit)
            return [_doc_to_brand(doc) async for doc in cursor]
        except Exception:  # noqa: BLE001
            logger.exception("brand_registry_by_ingredient_failed")
            return []

    async def by_manufacturer(self, manufacturer: str, *, limit: int = 25) -> list[BrandRecord]:
        if not manufacturer:
            return []
        try:
            cursor = self.db.drug_brands.find(
                {
                    "manufacturer": {
                        "$regex": f"^{manufacturer}",
                        "$options": "i",
                    }
                }
            ).limit(limit)
            return [_doc_to_brand(doc) async for doc in cursor]
        except Exception:  # noqa: BLE001
            logger.exception("brand_registry_by_manufacturer_failed")
            return []
