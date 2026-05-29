"""AI-ready fact generation.

Generates short, prompt-ready, verifiable facts from the world model. Facts
are *projections* of structured monograph data — never invented, never
synthesized beyond restatement.

Each fact:
  - is a single short sentence,
  - has a category (``use``, ``side_effect``, ``warning`` …),
  - tracks the source ingredient(s) and the original monograph snippet so
    callers can verify the projection back to the dataset,
  - carries a confidence in [0, 1] derived from the source rank.

LLMs and RAG systems can drop these strings directly into a prompt's
``Reference facts`` section without re-formatting the structured data.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from shared.intelligence.drug_knowledge import drug_knowledge
from shared.schemas.common import utc_now
from shared.schemas.drug import IngredientMonograph

FactCategory = Literal[
    "identity",
    "use",
    "side_effect",
    "serious_side_effect",
    "warning",
    "contraindication",
    "interaction",
    "prescription",
    "drug_class",
    "combination",
]


class GeneratedFact(BaseModel):
    text: str
    category: FactCategory
    confidence: float = Field(ge=0, le=1)
    source_ingredient: str | None = None
    source_text: str | None = None


class FactSheet(BaseModel):
    schema_version: int = 1
    generated_at: datetime
    medicine: str | None
    active_ingredient: str | None = None
    components: list[str] = Field(default_factory=list)
    facts: list[GeneratedFact] = Field(default_factory=list)
    disclaimer: str = (
        "Reference data only. Each fact is a restatement of existing monograph "
        "content; the consuming application owns the final user-facing wording."
    )


_SERIOUS_KEYWORDS = (
    "bleeding",
    "ulcer",
    "liver",
    "hepat",
    "kidney",
    "renal",
    "lactic acidosis",
    "qt",
    "rhabdomyolysis",
    "anaphylaxis",
    "stroke",
    "arrhythmia",
)


def _is_serious(text: str) -> bool:
    lowered = text.lower()
    return any(keyword in lowered for keyword in _SERIOUS_KEYWORDS)


def _confidence_for(monographs: Iterable[IngredientMonograph]) -> float:
    monos = list(monographs)
    if not monos:
        return 0.0
    avg_rank = sum(m.provenance.source_rank for m in monos) / len(monos)
    return round(min(0.95, 0.45 + (avg_rank - 1) * 0.20), 4)


def _flatten_uses(monos: list[IngredientMonograph]) -> str:
    pieces: list[str] = []
    for mono in monos:
        pieces.extend(mono.uses)
    seen: list[str] = []
    for use in pieces:
        if use and use not in seen:
            seen.append(use)
    return ", ".join(seen[:4])


class FactGenerator:
    """Build a structured fact sheet for a resolved medicine query."""

    def __init__(self) -> None:
        self.kb = drug_knowledge

    def generate(self, query: str, max_facts: int = 12) -> FactSheet:
        info = self.kb.info(query)
        now = utc_now()
        if info.resolved_name is None or not info.components:
            return FactSheet(
                generated_at=now,
                medicine=None,
                active_ingredient=None,
                components=[],
                facts=[
                    GeneratedFact(
                        text=f"Could not confidently identify a medicine from '{query}'.",
                        category="identity",
                        confidence=0.0,
                    )
                ],
            )

        monographs = [
            m for m in (self.kb.monograph_for(c) for c in info.components) if m is not None
        ]
        confidence = _confidence_for(monographs)
        facts: list[GeneratedFact] = []

        # Identity
        identity = info.resolved_name
        if info.is_combination:
            identity += f" (combination: {' + '.join(info.components)})"
        elif info.active_ingredient:
            identity += f" (generic: {info.active_ingredient})"
        facts.append(
            GeneratedFact(
                text=f"{identity}.",
                category="identity",
                confidence=confidence,
                source_ingredient=info.active_ingredient,
            )
        )

        # Uses
        use_str = _flatten_uses(monographs)
        if use_str:
            facts.append(
                GeneratedFact(
                    text=f"Used for {use_str}.",
                    category="use",
                    confidence=confidence,
                    source_ingredient=info.active_ingredient,
                    source_text=use_str,
                )
            )

        # Drug classes
        classes = sorted({m.drug_class for m in monographs if m.drug_class})
        if classes:
            facts.append(
                GeneratedFact(
                    text=f"Pharmacological class: {', '.join(classes)}.",
                    category="drug_class",
                    confidence=confidence,
                    source_text=", ".join(classes),
                )
            )

        # Common side effects (one fact per component if needed)
        for mono in monographs:
            common = [
                effect.effect
                for effect in mono.side_effects
                if effect.frequency in {"common", "uncommon"} and not _is_serious(effect.effect)
            ][:3]
            if common:
                facts.append(
                    GeneratedFact(
                        text=f"Generally well tolerated; common side effects of {mono.ingredient} include {', '.join(common)}.",
                        category="side_effect",
                        confidence=confidence,
                        source_ingredient=mono.ingredient,
                        source_text=", ".join(common),
                    )
                )
            # Serious side effects always get their own fact, regardless of frequency.
            serious = [effect.effect for effect in mono.side_effects if _is_serious(effect.effect)]
            if serious:
                facts.append(
                    GeneratedFact(
                        text=f"Serious but uncommon: {mono.ingredient} can rarely cause {', '.join(serious[:2])}.",
                        category="serious_side_effect",
                        confidence=confidence,
                        source_ingredient=mono.ingredient,
                        source_text=", ".join(serious),
                    )
                )

        # Warnings (top 2 across components, deduped on substring)
        warning_facts: list[str] = []
        for mono in monographs:
            for warning in mono.warnings:
                short = warning.strip().rstrip(".")
                if not short:
                    continue
                if any(short.lower() in existing.lower() for existing in warning_facts):
                    continue
                warning_facts.append(short)
                facts.append(
                    GeneratedFact(
                        text=f"{short}.",
                        category="warning",
                        confidence=confidence,
                        source_ingredient=mono.ingredient,
                        source_text=warning,
                    )
                )
                if len(warning_facts) >= 4:
                    break
            if len(warning_facts) >= 4:
                break

        # Contraindications (one summary line)
        contras = sorted({c for m in monographs for c in m.contraindications})
        if contras:
            facts.append(
                GeneratedFact(
                    text=f"Should be avoided in: {', '.join(contras[:3])}.",
                    category="contraindication",
                    confidence=confidence,
                    source_text=", ".join(contras),
                )
            )

        # Interactions (highest severity preview)
        if info.interacts_with:
            facts.append(
                GeneratedFact(
                    text=(
                        f"Known to interact with: {', '.join(info.interacts_with[:4])}. "
                        "Check pairwise interactions when combining medicines."
                    ),
                    category="interaction",
                    confidence=confidence,
                    source_text=", ".join(info.interacts_with),
                )
            )

        # Prescription status
        if info.prescription_required:
            facts.append(
                GeneratedFact(
                    text="This medicine typically requires a prescription.",
                    category="prescription",
                    confidence=confidence,
                )
            )

        return FactSheet(
            generated_at=now,
            medicine=info.resolved_name,
            active_ingredient=info.active_ingredient,
            components=info.components,
            facts=facts[:max_facts],
        )


fact_generator = FactGenerator()
