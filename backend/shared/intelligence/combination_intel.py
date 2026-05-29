"""Combination drug intelligence.

Surfaces, per-ingredient, what a combination drug inherits from each of its
components: which uses, side effects, warnings, contraindications, and
interaction partners came from where. The consumer (or an end-user UI) can
then explain — for example — why Combiflam can cause acidity (from
Ibuprofen) but is also commonly safe for fever (from Paracetamol).

This is a projection. No new facts are invented; every contribution is read
from the existing per-component monograph.
"""

from __future__ import annotations

from shared.intelligence.drug_knowledge import drug_knowledge
from shared.intelligence.medicine_registry import medicine_registry
from shared.schemas.combination import (
    CombinationDrugProfile,
    IngredientContribution,
    PropagatedInteraction,
)
from shared.schemas.common import utc_now


class CombinationIntelligence:
    def __init__(self) -> None:
        self.kb = drug_knowledge

    def profile(self, query: str) -> CombinationDrugProfile:
        info = self.kb.info(query)
        now = utc_now()
        if info.resolved_name is None or not info.components:
            return CombinationDrugProfile(
                generated_at=now,
                brand=None,
                active_ingredient=None,
                is_combination=False,
                notes="medicine not resolved",
            )

        contributions: list[IngredientContribution] = []
        propagated: list[PropagatedInteraction] = []
        for component in info.components:
            mono = self.kb.monograph_for(component)
            if mono is None:
                continue
            partners: list[str] = []
            for partner in self.kb._interacts_with([component]):  # noqa: SLF001
                partners.append(partner)
                key = frozenset({component, partner})
                itx = self.kb.interactions.get(key)
                if itx is not None:
                    propagated.append(
                        PropagatedInteraction(
                            via_ingredient=component,
                            partner_ingredient=partner,
                            severity=itx.severity,
                            mechanism=itx.mechanism,
                            recommendation=itx.recommendation,
                        )
                    )
            contributions.append(
                IngredientContribution(
                    ingredient=mono.ingredient,
                    drug_class=mono.drug_class,
                    contributes_uses=list(mono.uses),
                    contributes_side_effects=[se.effect for se in mono.side_effects],
                    contributes_warnings=list(mono.warnings),
                    contributes_contraindications=list(mono.contraindications),
                    interacts_with=partners,
                )
            )

        # Order interactions by severity (most severe first) for predictable
        # downstream rendering.
        severity_rank = {"major": 3, "moderate": 2, "minor": 1}
        propagated.sort(key=lambda p: severity_rank.get(p.severity, 0), reverse=True)

        notes: str | None = None
        if not info.is_combination:
            notes = "single-ingredient medicine; one contribution returned"

        return CombinationDrugProfile(
            generated_at=now,
            brand=info.resolved_name,
            active_ingredient=info.active_ingredient,
            is_combination=info.is_combination,
            components=info.components,
            contributions=contributions,
            propagated_interactions=propagated,
            notes=notes,
        )


combination_intel = CombinationIntelligence()
