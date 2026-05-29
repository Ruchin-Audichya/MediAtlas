"""Indian brand catalog contracts.

These shapes come from large brand catalogs (e.g., the A-Z Indian medicines
dataset) and complement — not replace — the per-ingredient monographs in
``drug_knowledge``. A brand record carries the marketing identity (name,
manufacturer, pack, price) and a parsed link to the active ingredients;
clinical reference data (side effects, warnings, interactions) continues
to come from the monograph layer.

Combining both gives MediAtlas the unique property that a query for any of
~250k Indian brands resolves to the canonical molecule(s) and inherits all
of the world model's facts automatically.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class BrandIngredient(BaseModel):
    """One parsed component of a brand's composition."""

    ingredient: str
    strength: str | None = None  # e.g. "500mg", "30mg/5ml"


class BrandRecord(BaseModel):
    """A single Indian brand with parsed composition.

    Optional fields are nullable because not every dataset row has every
    column; the ingestion pipeline preserves what is present and drops what
    is empty.
    """

    schema_version: int = 1
    brand_id: str
    name: str
    canonical_name: str  # lower-cased, alnum-only key for lookup
    manufacturer: str | None = None
    type: str | None = None  # allopathy / ayurvedic / homeopathy / unani
    dosage_form: str | None = None  # tablet / syrup / capsule / ...
    pack_size: str | None = None
    price: float | None = None
    currency: str = "INR"
    is_discontinued: bool = False
    composition: list[BrandIngredient] = Field(default_factory=list)
    ingredient_keys: list[str] = Field(default_factory=list)  # lower-cased ingredient names
    source: str = "indian_brand_catalog"
    source_rank: int = 2
    last_updated: datetime | None = None


class BrandResolveResponse(BaseModel):
    """Top-N brand match for a free-text query."""

    schema_version: int = 1
    query: str
    matches: list[BrandRecord] = Field(default_factory=list)
    resolved_ingredients: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0, le=1)
