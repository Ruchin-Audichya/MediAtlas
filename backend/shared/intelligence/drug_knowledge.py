"""Drug knowledge base.

Loads the versioned drug-knowledge dataset and serves reference monographs and
drug-drug interaction reports. Interactions and monographs are keyed at the
active-ingredient (molecule) level; brands resolve to ingredients via the
existing medicine registry, and combination drugs decompose into their
components so a brand inherits all relevant facts automatically.

This module serves structured reference facts only. Patient-specific reasoning,
dosing decisions, and safety wording remain the responsibility of the consuming
application.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from functools import lru_cache
from itertools import combinations as iter_pairs
from pathlib import Path

from shared.intelligence.medicine_registry import (
    GENERIC_TO_BRANDS,
    medicine_registry,
    normalize_text,
)
from shared.schemas.drug import (
    DrugInfoResponse,
    DrugInteraction,
    IngredientMonograph,
    InteractionPair,
    InteractionReport,
    SideEffect,
)

logger = logging.getLogger(__name__)

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "drug_knowledge_seed.json"

_SEVERITY_RANK = {"minor": 1, "moderate": 2, "major": 3}


class DrugKnowledgeBase:
    """In-memory drug knowledge index built from the seed dataset.

    A single shared instance is created at import time (``drug_knowledge``).
    The class is also constructible from an explicit payload for tests or for a
    future Mongo-backed loader that prefers ingested data over the seed.
    """

    def __init__(self, payload: dict) -> None:
        self.combinations: dict[str, list[str]] = payload.get("combinations", {})
        self.monographs: dict[str, IngredientMonograph] = {}
        self._mono_by_norm: dict[str, IngredientMonograph] = {}
        for raw in payload.get("monographs", []):
            mono = IngredientMonograph.model_validate(raw)
            self.monographs[mono.ingredient] = mono
            self._mono_by_norm[normalize_text(mono.ingredient)] = mono
            for alias in mono.aliases:
                self._mono_by_norm.setdefault(normalize_text(alias), mono)

        # Interaction index keyed by an order-independent frozenset of ingredients.
        self.interactions: dict[frozenset[str], DrugInteraction] = {}
        for raw in payload.get("interactions", []):
            itx = DrugInteraction.model_validate(raw)
            self.interactions[frozenset({itx.a, itx.b})] = itx

    # ----- ingredient resolution -------------------------------------------------

    def components_for_ingredient(self, active_ingredient: str) -> list[str]:
        """Decompose an active-ingredient string into component molecules."""
        if active_ingredient in self.combinations:
            return list(self.combinations[active_ingredient])
        norm = normalize_text(active_ingredient)
        for combo, comps in self.combinations.items():
            if normalize_text(combo) == norm:
                return list(comps)
        return [active_ingredient]

    def monograph_for(self, ingredient: str) -> IngredientMonograph | None:
        mono = self.monographs.get(ingredient)
        if mono is not None:
            return mono
        return self._mono_by_norm.get(normalize_text(ingredient))

    def _resolve_to_ingredients(self, medicine: str) -> tuple[str | None, str | None, list[str], float]:
        """Resolve free text to (canonical_brand, active_ingredient, component ingredients, confidence)."""
        match = medicine_registry.resolve(medicine)
        if match is None:
            # Maybe the caller passed an ingredient name directly.
            mono = self.monograph_for(medicine)
            if mono is not None:
                return None, mono.ingredient, [mono.ingredient], 0.75
            return None, None, [], 0.0
        profile = match.profile
        components = self.components_for_ingredient(profile.active_ingredient)
        return profile.name, profile.active_ingredient, components, match.confidence

    # ----- public API ------------------------------------------------------------

    def info(self, query: str) -> DrugInfoResponse:
        canonical, active, components, confidence = self._resolve_to_ingredients(query)
        now = datetime.now(UTC)
        if active is None:
            return DrugInfoResponse(
                generated_at=now,
                query=query,
                resolved_name=None,
                confidence=0.0,
            )

        profile = medicine_registry.catalog_by_name.get(canonical) if canonical else None
        monographs = [m for m in (self.monograph_for(c) for c in components) if m is not None]
        is_combination = len(components) > 1

        # Merge component facts into a single deduplicated view.
        side_effects = self._merge_side_effects(monographs)
        uses = self._merge_unique(m.uses for m in monographs)
        contraindications = self._merge_unique(m.contraindications for m in monographs)
        warnings = self._merge_unique(m.warnings for m in monographs)
        dosage_forms = self._merge_unique(m.dosage_forms for m in monographs)
        drug_classes = self._merge_unique([[m.drug_class] for m in monographs if m.drug_class])
        prescription_required = any(m.prescription_required for m in monographs)
        dosing_note = next((m.dosing_note for m in monographs if m.dosing_note), None)

        brands = list(GENERIC_TO_BRANDS.get(active, (canonical,) if canonical else ()))
        interacts_with = self._interacts_with(components)

        return DrugInfoResponse(
            generated_at=now,
            query=query,
            resolved_name=canonical or active,
            confidence=round(confidence, 4),
            active_ingredient=active,
            is_combination=is_combination,
            components=components,
            category=profile.category if profile else None,
            brands=brands,
            drug_classes=drug_classes,
            uses=uses,
            side_effects=side_effects,
            contraindications=contraindications,
            warnings=warnings,
            dosage_forms=dosage_forms,
            prescription_required=prescription_required,
            dosing_note=dosing_note,
            interacts_with=interacts_with,
            monographs=monographs,
        )

    def interactions_for(self, medicines: list[str]) -> InteractionReport:
        now = datetime.now(UTC)
        resolved: dict[str, str | None] = {}
        unresolved: list[str] = []
        # Map each input medicine to its component ingredients.
        medicine_components: dict[str, list[str]] = {}
        for medicine in medicines:
            canonical, active, components, _ = self._resolve_to_ingredients(medicine)
            label = canonical or active
            resolved[medicine] = label
            if active is None:
                unresolved.append(medicine)
            else:
                medicine_components[medicine] = components

        pairs: list[InteractionPair] = []
        seen: set[frozenset[str]] = set()
        for med_a, med_b in iter_pairs(medicine_components.keys(), 2):
            for ing_a in medicine_components[med_a]:
                for ing_b in medicine_components[med_b]:
                    if ing_a == ing_b:
                        continue
                    key = frozenset({ing_a, ing_b})
                    itx = self.interactions.get(key)
                    if itx is None:
                        continue
                    dedupe_key = frozenset({med_a, med_b, ing_a, ing_b})
                    if dedupe_key in seen:
                        continue
                    seen.add(dedupe_key)
                    pairs.append(
                        InteractionPair(
                            medicine_a=resolved[med_a] or med_a,
                            medicine_b=resolved[med_b] or med_b,
                            ingredient_a=ing_a,
                            ingredient_b=ing_b,
                            severity=itx.severity,
                            mechanism=itx.mechanism,
                            recommendation=itx.recommendation,
                        )
                    )

        pairs.sort(key=lambda p: _SEVERITY_RANK.get(p.severity, 0), reverse=True)
        highest = pairs[0].severity if pairs else None
        return InteractionReport(
            generated_at=now,
            medicines=medicines,
            resolved=resolved,
            unresolved=unresolved,
            highest_severity=highest,
            interaction_count=len(pairs),
            interactions=pairs,
        )

    # ----- helpers ---------------------------------------------------------------

    def _interacts_with(self, components: list[str]) -> list[str]:
        partners: set[str] = set()
        component_set = set(components)
        for key in self.interactions:
            overlap = key & component_set
            if overlap:
                partners.update(key - component_set)
        return sorted(partners)

    @staticmethod
    def _merge_side_effects(monographs: list[IngredientMonograph]) -> list[SideEffect]:
        best: dict[str, SideEffect] = {}
        order = {"common": 3, "uncommon": 2, "rare": 1, "unknown": 0}
        for mono in monographs:
            for effect in mono.side_effects:
                key = effect.effect.lower()
                current = best.get(key)
                if current is None or order[effect.frequency] > order[current.frequency]:
                    best[key] = effect
        return sorted(best.values(), key=lambda e: order[e.frequency], reverse=True)

    @staticmethod
    def _merge_unique(lists) -> list[str]:
        seen: list[str] = []
        for sublist in lists:
            for item in sublist:
                if item not in seen:
                    seen.append(item)
        return seen


@lru_cache(maxsize=1)
def _load_seed_payload() -> dict:
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))


def _build_default() -> DrugKnowledgeBase:
    return DrugKnowledgeBase(_load_seed_payload())


drug_knowledge = _build_default()
