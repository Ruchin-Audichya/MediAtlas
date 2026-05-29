"""Patient safety classifier.

Projects monograph data into the patient-facing safety facets that real consumer
apps need at the surface (food/alcohol/pregnancy/breastfeeding/elderly/pediatric/
driving). Categorization is **keyword-based** over the verbatim warning, side
effect, and contraindication text already in the dataset.

We deliberately do NOT synthesize new clinical claims — the categorizer either
finds enough signal in the source text to bucket a warning, or it leaves it in
the generic ``other_warnings`` list. Empty buckets always mean "no signal in
the source data", never "safe by default".
"""

from __future__ import annotations

from collections.abc import Iterable

from shared.intelligence.drug_knowledge import drug_knowledge
from shared.schemas.common import utc_now
from shared.schemas.drug import IngredientMonograph, SideEffect
from shared.schemas.safety import (
    CategorizedWarning,
    PatientSafetySummary,
    SafetyLevel,
    Severity,
)

# Keyword sets per category. Lowercase, ordered roughly by specificity. Each
# match is conservative: requires the keyword to appear as a substring of the
# lowercased source text. The keyword set is intentionally short to avoid
# over-categorizing.
_FOOD_KEYWORDS = (
    "food",
    "with meals",
    "before meals",
    "empty stomach",
    "fruit juice",
    "grapefruit",
    "separate dosing",
    "absorption",
    "calcium",
    "iron",
    "antacid",
)
_ALCOHOL_KEYWORDS = ("alcohol", "drinking", "ethanol")
_PREGNANCY_KEYWORDS = ("pregnan", "pregnancy", "trimester", "teratogen")
_BREASTFEEDING_KEYWORDS = ("breastfeed", "lactation", "nursing")
_ELDERLY_KEYWORDS = ("elderly", "older adults", "geriatric", "age >= 65", "age over")
_PEDIATRIC_KEYWORDS = (
    "child",
    "children",
    "infant",
    "neonat",
    "pediatric",
    "paediatric",
    "reye",  # children + viral illness => Reye syndrome warning on aspirin
)
_DRIVING_KEYWORDS = (
    "drive",
    "driving",
    "operate machinery",
    "drowsiness",
    "sedation",
    "sedating",
)

# Words that escalate a side effect into the "serious" bucket regardless of
# its frequency tag. These are organ-system words that map to mechanisms a
# consumer LLM should always surface prominently.
_SERIOUS_KEYWORDS = (
    "bleeding",
    "ulcer",
    "liver",
    "hepat",
    "kidney",
    "renal",
    "lactic acidosis",
    "qt prolongation",
    "rhabdomyolysis",
    "anaphylaxis",
    "stevens",
    "stroke",
    "heart attack",
    "arrhythmia",
    "neuropsych",
    "mood",
    "stevens-johnson",
    "agranulocytosis",
)


def _matches(text: str, keywords: Iterable[str]) -> bool:
    lowered = text.lower()
    return any(keyword in lowered for keyword in keywords)


def _classify_side_effect(effect: SideEffect) -> str:
    """Return ``"serious"`` or ``"common"`` for one side effect.

    Anything frequency-tagged ``common`` or ``uncommon`` defaults to
    ``"common"`` (consumer-visible at the surface). Anything matching a
    serious keyword escalates regardless of frequency.
    """
    if _matches(effect.effect, _SERIOUS_KEYWORDS):
        return "serious"
    if effect.frequency in {"common", "uncommon"}:
        return "common"
    return "serious"  # rare/unknown frequency defaults to serious for safety


def _build_categorized_warnings(
    source_warnings: Iterable[str],
    *,
    source_ingredient: str | None,
) -> list[CategorizedWarning]:
    out: list[CategorizedWarning] = []
    for raw in source_warnings:
        text = raw.strip()
        if not text:
            continue
        out.append(
            CategorizedWarning(
                text=text,
                category="generic",
                source_ingredient=source_ingredient,
            )
        )
    return out


def _bucket_warning(warning: CategorizedWarning) -> str:
    """Return the bucket name a warning belongs in, or ``"other"``."""
    text = warning.text.lower()
    if _matches(text, _PREGNANCY_KEYWORDS):
        return "pregnancy"
    if _matches(text, _BREASTFEEDING_KEYWORDS):
        return "breastfeeding"
    if _matches(text, _PEDIATRIC_KEYWORDS):
        return "pediatric"
    if _matches(text, _ELDERLY_KEYWORDS):
        return "elderly"
    if _matches(text, _DRIVING_KEYWORDS):
        return "driving"
    if _matches(text, _ALCOHOL_KEYWORDS):
        return "alcohol"
    if _matches(text, _FOOD_KEYWORDS):
        return "food"
    return "other"


def _derive_safety_level(
    bucket_warnings: list[CategorizedWarning],
    contraindications: Iterable[str],
    *,
    bucket_keywords: Iterable[str],
) -> SafetyLevel:
    """Return ``avoid``/``caution``/``unknown`` for a given facet.

    Rule:
      - any ``contraindications`` entry that mentions the bucket's keywords -> ``avoid``
      - any warning in the bucket -> ``caution``
      - otherwise -> ``unknown`` (the safe, honest default)
    """
    for cx in contraindications:
        if _matches(cx, bucket_keywords):
            return "avoid"
    if bucket_warnings:
        return "caution"
    return "unknown"


class PatientSafetyService:
    """Build a ``PatientSafetySummary`` for a resolved medicine query."""

    def __init__(self) -> None:
        self.kb = drug_knowledge

    def summarize(self, query: str) -> PatientSafetySummary:
        info = self.kb.info(query)
        now = utc_now()

        if info.resolved_name is None:
            return PatientSafetySummary(
                generated_at=now,
                medicine=None,
                active_ingredient=None,
                components=[],
                confidence=0.0,
            )

        # Re-fetch monographs in their original (per-component) form so we can
        # record provenance per warning.
        monographs: list[IngredientMonograph] = [
            m
            for m in (self.kb.monograph_for(component) for component in info.components)
            if m is not None
        ]

        common_se: list[SideEffect] = []
        serious_se: list[SideEffect] = []
        seen_effects: set[str] = set()
        all_warnings: list[CategorizedWarning] = []
        all_contraindications: list[str] = []

        for mono in monographs:
            for effect in mono.side_effects:
                key = effect.effect.lower()
                if key in seen_effects:
                    continue
                seen_effects.add(key)
                target = serious_se if _classify_side_effect(effect) == "serious" else common_se
                target.append(effect)
            all_warnings.extend(
                _build_categorized_warnings(
                    mono.warnings, source_ingredient=mono.ingredient
                )
            )
            all_contraindications.extend(mono.contraindications)

        buckets: dict[str, list[CategorizedWarning]] = {
            "food": [],
            "alcohol": [],
            "pregnancy": [],
            "breastfeeding": [],
            "elderly": [],
            "pediatric": [],
            "driving": [],
            "other": [],
        }

        for warn in all_warnings:
            bucket = _bucket_warning(warn)
            warn.category = bucket
            buckets[bucket].append(warn)

        # Drug-drug interactions become CategorizedWarning entries too so the
        # consumer can iterate one shape across all interaction kinds.
        drug_interactions: list[CategorizedWarning] = []
        highest_severity: Severity | None = None
        severity_rank = {"minor": 1, "moderate": 2, "major": 3}
        for partner in info.interacts_with:
            key = None
            for component in info.components:
                pair = frozenset({component, partner})
                if pair in self.kb.interactions:
                    key = pair
                    break
            if key is None:
                continue
            itx = self.kb.interactions[key]
            drug_interactions.append(
                CategorizedWarning(
                    text=(
                        f"Interacts with {partner} ({itx.severity}): "
                        f"{itx.recommendation or itx.mechanism or 'use with caution'}"
                    ),
                    category="drug_interaction",
                    source_ingredient=next(iter(key - {partner}), None),
                )
            )
            if highest_severity is None or severity_rank[itx.severity] > severity_rank[highest_severity]:
                highest_severity = itx.severity

        confidence = self._confidence(info.confidence, monographs)
        sources = sorted({m.provenance.source for m in monographs}) if monographs else []

        return PatientSafetySummary(
            generated_at=now,
            medicine=info.resolved_name,
            active_ingredient=info.active_ingredient,
            components=info.components,
            common_side_effects=common_se,
            serious_side_effects=serious_se,
            drug_interactions=drug_interactions,
            food_interactions=buckets["food"],
            alcohol_interactions=buckets["alcohol"],
            pregnancy_warnings=buckets["pregnancy"],
            breastfeeding_warnings=buckets["breastfeeding"],
            elderly_warnings=buckets["elderly"],
            pediatric_warnings=buckets["pediatric"],
            driving_warnings=buckets["driving"],
            other_warnings=buckets["other"],
            pregnancy_safety=_derive_safety_level(
                buckets["pregnancy"], all_contraindications, bucket_keywords=_PREGNANCY_KEYWORDS
            ),
            breastfeeding_safety=_derive_safety_level(
                buckets["breastfeeding"], all_contraindications, bucket_keywords=_BREASTFEEDING_KEYWORDS
            ),
            driving_safety=_derive_safety_level(
                buckets["driving"], all_contraindications, bucket_keywords=_DRIVING_KEYWORDS
            ),
            highest_interaction_severity=highest_severity,
            confidence=confidence,
            sources=sources,
        )

    def _confidence(
        self,
        resolution_confidence: float,
        monographs: list[IngredientMonograph],
    ) -> float:
        if not monographs:
            return 0.0
        avg_rank = sum(m.provenance.source_rank for m in monographs) / len(monographs)
        # Rank-based factor: rank 1 -> 0.45, rank 3 -> 0.90.
        rank_factor = min(0.90, 0.30 + (avg_rank - 1) * 0.225)
        return round(min(1.0, resolution_confidence * 0.55 + rank_factor * 0.45), 4)


patient_safety_service = PatientSafetyService()
