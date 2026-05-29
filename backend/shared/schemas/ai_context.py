"""AI context packet — the sophisticated, single-shape contract for AI clients.

This is the response MediFast (and any other AI system) gets back from one call.
It bundles everything needed to answer "user wants this medicine" without the
caller orchestrating four endpoints:

- Resolved medicine identity
- Live availability (nearby stock, best pharmacy, shortage risk, summary)
- Reference drug knowledge (uses, side effects, warnings, contraindications)
- Drug-drug interactions (when the user is also taking other medicines)
- A flat, ordered ``facts`` array of human-readable strings an LLM can drop
  directly into a prompt without re-formatting structured data
- A ``meta`` block describing what was included, what degraded, and the cost

Every section degrades independently. A failure in one component never collapses
the packet — the corresponding section is marked ``degraded`` and the top-level
``partial`` flag is set so the consumer knows to soften confidence.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from shared.schemas.availability import (
    AvailabilityIntelligenceResponse,
    AvailabilitySummary,
    ResolvedMedicine,
)
from shared.schemas.drug import DrugInfoResponse, InteractionReport
from shared.schemas.safety import PatientSafetySummary


class PacketMeta(BaseModel):
    """Per-packet diagnostics so the caller can introspect and debug."""

    partial: bool = False
    sections_included: list[str] = Field(default_factory=list)
    sections_degraded: list[str] = Field(default_factory=list)
    request_id: str | None = None
    elapsed_ms: float | None = None
    schema_version: int = 2
    confidence: float = Field(default=0.0, ge=0, le=1)


class AIContextPacket(BaseModel):
    """One sophisticated, AI-ready packet for any AI consumer.

    Designed so the consumer can:
      - read ``summary`` for machine decisions (available? recommend substitutes? interactions?),
      - read ``facts`` for direct LLM prompt insertion,
      - dive into ``availability`` / ``drug`` / ``interactions`` only when needed.
    """

    generated_at: datetime
    query: str
    location: dict[str, float] | None = None
    city: str | None = None

    medicine: ResolvedMedicine
    summary: AvailabilitySummary

    availability: AvailabilityIntelligenceResponse | None = None
    drug: DrugInfoResponse | None = None
    interactions: InteractionReport | None = None
    safety: PatientSafetySummary | None = Field(
        default=None,
        description=(
            "Patient-facing safety facets (common vs serious side effects, "
            "food/alcohol/pregnancy/breastfeeding/elderly/pediatric/driving "
            "warnings) projected from the underlying monographs. v2."
        ),
    )

    facts: list[str] = Field(
        default_factory=list,
        description="Ordered, human-readable, prompt-ready statements derived from the packet.",
    )
    disclaimer: str = (
        "Reference and operational data only. Not medical advice. The consuming "
        "application is responsible for patient-specific reasoning, safety "
        "language, and the final user-facing response."
    )
    meta: PacketMeta = Field(default_factory=PacketMeta)
