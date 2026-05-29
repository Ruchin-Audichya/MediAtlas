"""Combination drug intelligence contracts.

A combination drug is a single product (e.g., Combiflam, Montek LC) whose
``active_ingredient`` is a multi-molecule string. The world model already
decomposes those into components inside ``DrugKnowledgeBase``; this module
exposes the decomposition explicitly so consumers can:

- show the brand and its constituent ingredients,
- see which side effects came from which component,
- see how interactions propagate (any interaction on any component applies
  to the whole brand).

Nothing here is invented — it is a faithful projection of the per-component
monographs and the interaction index that already exists.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["minor", "moderate", "major"]


class IngredientContribution(BaseModel):
    """What a single ingredient contributes to a combination's profile."""

    ingredient: str
    drug_class: str | None = None
    contributes_uses: list[str] = Field(default_factory=list)
    contributes_side_effects: list[str] = Field(default_factory=list)
    contributes_warnings: list[str] = Field(default_factory=list)
    contributes_contraindications: list[str] = Field(default_factory=list)
    interacts_with: list[str] = Field(default_factory=list)


class PropagatedInteraction(BaseModel):
    """An interaction that applies to the combination via one of its components."""

    via_ingredient: str
    partner_ingredient: str
    severity: Severity
    mechanism: str | None = None
    recommendation: str | None = None


class CombinationDrugProfile(BaseModel):
    """Full combination view for a single resolved medicine.

    ``is_combination = False`` is a valid answer: if the resolved medicine is a
    single-molecule drug, this profile still contains the (single) ingredient
    contribution so callers can use one shape regardless.
    """

    schema_version: int = 1
    generated_at: datetime
    brand: str | None = None
    active_ingredient: str | None = None
    is_combination: bool = False
    components: list[str] = Field(default_factory=list)
    contributions: list[IngredientContribution] = Field(default_factory=list)
    propagated_interactions: list[PropagatedInteraction] = Field(default_factory=list)
    notes: str | None = None
