"""Drug knowledge contracts.

These are the reference-data shapes any AI app can consume: monographs (side
effects, uses, warnings, contraindications) and drug-drug interaction reports.

Interactions and monographs are modeled at the active-ingredient (molecule)
level. Brands inherit from their ingredient(s); combination drugs merge the
monographs of their components. MediAtlas serves structured facts only — the
consuming app owns patient-specific reasoning and safety language.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Frequency = Literal["common", "uncommon", "rare", "unknown"]
Severity = Literal["minor", "moderate", "major"]


class SideEffect(BaseModel):
    effect: str
    frequency: Frequency = "unknown"


class Provenance(BaseModel):
    source: str = "seed_reference"
    source_rank: int = 1
    last_updated: datetime | None = None


class IngredientMonograph(BaseModel):
    """Monograph for a single active ingredient (molecule)."""

    ingredient: str
    drug_class: str | None = None
    aliases: list[str] = Field(default_factory=list)
    uses: list[str] = Field(default_factory=list)
    mechanism: str | None = None
    side_effects: list[SideEffect] = Field(default_factory=list)
    contraindications: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    dosage_forms: list[str] = Field(default_factory=list)
    prescription_required: bool = False
    dosing_note: str | None = None
    provenance: Provenance = Field(default_factory=Provenance)


class DrugInteraction(BaseModel):
    """A directionless interaction between two active ingredients."""

    a: str
    b: str
    severity: Severity
    mechanism: str | None = None
    recommendation: str | None = None
    provenance: Provenance = Field(default_factory=Provenance)


class DrugInfoResponse(BaseModel):
    """Resolved-medicine monograph view returned by ``/drug/info``.

    For combination medicines, ``components`` lists each active ingredient and
    the top-level lists are the merged union across components.
    """

    schema_version: int = 1
    generated_at: datetime
    query: str
    resolved_name: str | None
    confidence: float = Field(ge=0, le=1)
    active_ingredient: str | None = None
    is_combination: bool = False
    components: list[str] = Field(default_factory=list)
    category: str | None = None
    brands: list[str] = Field(default_factory=list)
    drug_classes: list[str] = Field(default_factory=list)
    uses: list[str] = Field(default_factory=list)
    side_effects: list[SideEffect] = Field(default_factory=list)
    contraindications: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    dosage_forms: list[str] = Field(default_factory=list)
    prescription_required: bool = False
    dosing_note: str | None = None
    interacts_with: list[str] = Field(default_factory=list)
    monographs: list[IngredientMonograph] = Field(default_factory=list)
    disclaimer: str = (
        "Reference data only. Not medical advice. The consuming application is "
        "responsible for patient-specific reasoning and safety guidance."
    )


class InteractionPair(BaseModel):
    medicine_a: str
    medicine_b: str
    ingredient_a: str
    ingredient_b: str
    severity: Severity
    mechanism: str | None = None
    recommendation: str | None = None


class InteractionReport(BaseModel):
    """Pairwise interaction report across a set of medicines."""

    schema_version: int = 1
    generated_at: datetime
    medicines: list[str]
    resolved: dict[str, str | None]
    unresolved: list[str] = Field(default_factory=list)
    highest_severity: Severity | None = None
    interaction_count: int = 0
    interactions: list[InteractionPair] = Field(default_factory=list)
    disclaimer: str = (
        "Reference data only. Not medical advice. The consuming application is "
        "responsible for patient-specific reasoning and safety guidance."
    )
