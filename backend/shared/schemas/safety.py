"""Patient safety intelligence contracts.

These shapes structure existing monograph data into the categories a consumer
LLM or chat assistant actually needs at the surface: common vs serious side
effects, food/alcohol/pregnancy/elderly/pediatric/driving guidance, and a
flat list of "facts" already classified by severity.

Critically, this module does **not invent** medicine facts. Every line returned
here is derived from text already present in the monograph (warnings,
side_effects, contraindications, drug_class). Categorization is keyword-based
and intentionally conservative: when in doubt, a warning is dropped from the
specialized bucket and stays in the generic ``warnings`` list rather than being
synthesized into a stronger claim.

Consumers (e.g., MediFast) own the patient-specific reasoning and the final
wording shown to the user.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from shared.schemas.drug import SideEffect

Severity = Literal["minor", "moderate", "major"]
SafetyLevel = Literal["safe", "caution", "avoid", "unknown"]


class CategorizedWarning(BaseModel):
    """A single warning classified into a category.

    ``text`` is verbatim from the source monograph (no synthesis). ``category``
    is derived purely from keyword matching on that text.
    """

    text: str
    category: str
    source_ingredient: str | None = None


class PatientSafetySummary(BaseModel):
    """Patient-safety facets distilled from one or more monographs.

    Every list is a *projection* of the underlying monograph(s); nothing here is
    invented. Empty lists explicitly mean "no signal in the source data" — not
    "safe". Consumers must not interpret an empty list as a green light.
    """

    schema_version: int = 1
    generated_at: datetime
    medicine: str | None = None
    active_ingredient: str | None = None
    components: list[str] = Field(default_factory=list)

    # Side effects, split by frequency. Common = listed as ``common`` or
    # ``uncommon`` in the source. Serious = anything containing serious-impact
    # words (bleeding, liver, kidney, lactic acidosis, QT, rhabdomyolysis, etc.)
    # regardless of frequency, or anything frequency-tagged ``rare`` that maps
    # to a serious mechanism.
    common_side_effects: list[SideEffect] = Field(default_factory=list)
    serious_side_effects: list[SideEffect] = Field(default_factory=list)

    # Specialized warning buckets. Each entry is ``CategorizedWarning`` so the
    # consumer can show provenance (which ingredient surfaced the warning, in
    # combination drugs).
    drug_interactions: list[CategorizedWarning] = Field(default_factory=list)
    food_interactions: list[CategorizedWarning] = Field(default_factory=list)
    alcohol_interactions: list[CategorizedWarning] = Field(default_factory=list)
    pregnancy_warnings: list[CategorizedWarning] = Field(default_factory=list)
    breastfeeding_warnings: list[CategorizedWarning] = Field(default_factory=list)
    elderly_warnings: list[CategorizedWarning] = Field(default_factory=list)
    pediatric_warnings: list[CategorizedWarning] = Field(default_factory=list)
    driving_warnings: list[CategorizedWarning] = Field(default_factory=list)

    # Holistic levels — derived, conservative defaults. ``unknown`` is the
    # honest answer when source data is silent, and is the safe default.
    pregnancy_safety: SafetyLevel = "unknown"
    breastfeeding_safety: SafetyLevel = "unknown"
    driving_safety: SafetyLevel = "unknown"

    # Highest interaction severity if known (from drug-drug interactions).
    highest_interaction_severity: Severity | None = None

    # Anything in the source ``warnings`` list that didn't match a specialized
    # bucket goes here, so we never lose information from the monograph.
    other_warnings: list[CategorizedWarning] = Field(default_factory=list)

    # Source metadata so the consumer can decide how much weight to give the
    # answer. ``confidence`` is a 0..1 blend of resolution confidence and the
    # source rank of the underlying monograph(s).
    confidence: float = Field(default=0.0, ge=0, le=1)
    sources: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "Reference data only. Categorization is keyword-derived from existing "
        "monograph text and is intentionally conservative. The consuming "
        "application is responsible for patient-specific reasoning and the "
        "final user-facing wording."
    )
