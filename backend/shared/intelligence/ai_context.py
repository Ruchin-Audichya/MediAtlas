"""AI context packet assembly.

Composes the existing intelligence components (availability + drug knowledge)
into the single sophisticated packet that ``GET /ai/context`` returns. Reuses
``AvailabilityIntelligenceService`` and ``drug_knowledge`` rather than
reimplementing them, and folds them together with a flat ``facts`` array that
LLMs can drop directly into a prompt.

Section-level degradation is preserved: if availability times out but drug
knowledge is fine, the packet still returns the drug section, ``partial`` is set,
and ``meta.sections_degraded`` lists what failed.
"""

from __future__ import annotations

import asyncio
import logging
from time import perf_counter

from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.intelligence.availability import AvailabilityIntelligenceService
from shared.intelligence.drug_knowledge import drug_knowledge
from shared.intelligence.patient_safety import patient_safety_service
from shared.schemas.ai_context import AIContextPacket, PacketMeta
from shared.schemas.availability import AvailabilitySummary, ResolvedMedicine
from shared.schemas.common import utc_now

logger = logging.getLogger(__name__)


class AIContextAssembler:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.db = db
        self.availability = AvailabilityIntelligenceService(db)

    async def assemble(
        self,
        query: str,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float = 5.0,
        city: str | None = None,
        also_taking: list[str] | None = None,
        include_availability: bool = True,
        include_drug: bool = True,
        include_interactions: bool = True,
        inventory_limit: int = 10,
        request_id: str | None = None,
    ) -> AIContextPacket:
        started = perf_counter()
        also_taking = [m for m in (also_taking or []) if m and m.strip()]

        availability, drug, interactions = await asyncio.gather(
            self._safe_availability(
                query, latitude, longitude, radius_km, city, inventory_limit, include_availability
            ),
            self._safe_drug(query, include_drug),
            self._safe_interactions(query, also_taking, include_interactions),
        )

        # Patient safety is a v2 addition; build it from the same query so it
        # never depends on a degraded availability lookup. If drug knowledge
        # itself failed, safety degrades to None (it can't be projected).
        safety = self._safe_safety(query, drug)

        sections_included: list[str] = []
        sections_degraded: list[str] = []
        for name, value in (
            ("availability", availability),
            ("drug", drug),
            ("interactions", interactions),
            ("safety", safety),
        ):
            if value is None:
                continue
            sections_included.append(name)
            if isinstance(value, dict) and value.get("_degraded"):
                sections_degraded.append(name)

        # Resolve canonical identity from whichever section gave the best signal.
        medicine = self._best_resolution(availability, drug)
        summary = self._summary(availability, drug, interactions)
        facts = self._build_facts(query, medicine, summary, availability, drug, interactions)

        partial = bool(sections_degraded) or (
            availability is not None and not isinstance(availability, dict) and availability.partial
        )

        location = (
            {"latitude": latitude, "longitude": longitude}
            if latitude is not None and longitude is not None
            else None
        )

        return AIContextPacket(
            generated_at=utc_now(),
            query=query,
            location=location,
            city=city,
            medicine=medicine,
            summary=summary,
            availability=availability if not isinstance(availability, dict) else None,
            drug=drug if not isinstance(drug, dict) else None,
            interactions=interactions if not isinstance(interactions, dict) else None,
            safety=safety if not isinstance(safety, dict) else None,
            facts=facts,
            meta=PacketMeta(
                partial=partial,
                sections_included=sections_included,
                sections_degraded=sections_degraded,
                request_id=request_id,
                elapsed_ms=round((perf_counter() - started) * 1000, 2),
                confidence=self._packet_confidence(medicine, drug, sections_degraded),
            ),
        )

    # ----- safe section gathering ----------------------------------------------

    async def _safe_availability(
        self,
        query: str,
        latitude: float | None,
        longitude: float | None,
        radius_km: float,
        city: str | None,
        limit: int,
        include: bool,
    ):
        if not include:
            return None
        try:
            return await self.availability.compose(
                query=query,
                latitude=latitude,
                longitude=longitude,
                radius_km=radius_km,
                city=city,
                inventory_limit=limit,
            )
        except Exception:
            logger.exception("ai_context_availability_failed", extra={"query": query})
            return {"_degraded": True, "section": "availability"}

    async def _safe_drug(self, query: str, include: bool):
        if not include:
            return None
        try:
            return drug_knowledge.info(query)
        except Exception:
            logger.exception("ai_context_drug_failed", extra={"query": query})
            return {"_degraded": True, "section": "drug"}

    async def _safe_interactions(
        self,
        query: str,
        also_taking: list[str],
        include: bool,
    ):
        if not include:
            return None
        names = [query, *also_taking] if also_taking else [query]
        # A single-medicine list cannot interact with itself; only run when there
        # is a second medicine to compare against.
        if len(names) < 2:
            return drug_knowledge.interactions_for(names)
        try:
            return drug_knowledge.interactions_for(names)
        except Exception:
            logger.exception("ai_context_interactions_failed", extra={"query": query})
            return {"_degraded": True, "section": "interactions"}

    def _safe_safety(self, query: str, drug):
        """Build the patient-safety projection. Skipped if drug knowledge degraded."""
        if drug is None:
            return None
        if isinstance(drug, dict) and drug.get("_degraded"):
            return {"_degraded": True, "section": "safety"}
        try:
            return patient_safety_service.summarize(query)
        except Exception:
            logger.exception("ai_context_safety_failed", extra={"query": query})
            return {"_degraded": True, "section": "safety"}

    def _packet_confidence(
        self,
        medicine: ResolvedMedicine,
        drug,
        sections_degraded: list[str],
    ) -> float:
        """Blend resolution confidence, drug source rank, and degradation."""
        base = float(medicine.confidence or 0.0)
        rank_factor = 0.0
        if drug is not None and not isinstance(drug, dict) and drug.monographs:
            avg_rank = sum(m.provenance.source_rank for m in drug.monographs) / len(drug.monographs)
            rank_factor = min(0.40, 0.20 + (avg_rank - 1) * 0.10)
        # Each degraded section costs us a small confidence haircut.
        penalty = min(0.30, 0.08 * len(sections_degraded))
        return round(min(1.0, max(0.0, base * 0.7 + rank_factor - penalty)), 4)

    # ----- summary + facts -----------------------------------------------------

    def _best_resolution(self, availability, drug) -> ResolvedMedicine:
        if availability is not None and not isinstance(availability, dict):
            return availability.medicine
        if drug is not None and not isinstance(drug, dict) and drug.resolved_name:
            return ResolvedMedicine(
                query=drug.query,
                resolved_name=drug.resolved_name,
                generic=drug.active_ingredient,
                category=drug.category,
                confidence=drug.confidence,
            )
        # Last-resort: unresolved.
        query_text = (
            availability.query
            if availability is not None and not isinstance(availability, dict)
            else (drug.query if drug is not None and not isinstance(drug, dict) else "")
        )
        return ResolvedMedicine(query=query_text, resolved_name=None, confidence=0.0)

    def _summary(self, availability, drug, interactions) -> AvailabilitySummary:
        if availability is not None and not isinstance(availability, dict):
            base = availability.summary.model_copy()
        else:
            base = AvailabilitySummary(available_nearby=False)

        # Promote interaction risk into the summary so callers can branch on it
        # without inspecting the interactions block.
        if interactions is not None and not isinstance(interactions, dict):
            if interactions.highest_severity in {"moderate", "major"}:
                base.recommend_substitutes = True

        return base

    def _build_facts(
        self,
        query: str,
        medicine: ResolvedMedicine,
        summary: AvailabilitySummary,
        availability,
        drug,
        interactions,
    ) -> list[str]:
        """Build a flat, prompt-ready statement list from the structured packet.

        Order matters: identity first, then availability, then drug context,
        then interactions. Each line is a plain-English fact an LLM can quote.
        """
        facts: list[str] = []

        if medicine.resolved_name:
            generic = f" (generic: {medicine.generic})" if medicine.generic else ""
            facts.append(f"Identified medicine: {medicine.resolved_name}{generic}.")
        else:
            facts.append(f"Could not confidently identify a medicine from query '{query}'.")

        # Availability
        if availability is not None and not isinstance(availability, dict):
            if summary.available_nearby and summary.best_pharmacy_name:
                distance = (
                    f" ({summary.nearest_distance_km} km away)"
                    if summary.nearest_distance_km is not None
                    else ""
                )
                facts.append(
                    f"Available nearby at {summary.best_pharmacy_name}{distance} "
                    f"with up to {summary.max_stock_nearby} units in stock."
                )
            elif summary.available_nearby:
                facts.append(
                    f"Available nearby with up to {summary.max_stock_nearby} units in stock."
                )
            else:
                facts.append("Not currently available at nearby pharmacies in the requested radius.")

            if summary.shortage_risk >= 0.70:
                facts.append(
                    f"Forecast shortage risk is high ({summary.shortage_risk:.2f}); "
                    "expect demand pressure soon."
                )
            elif summary.shortage_risk >= 0.40:
                facts.append(f"Forecast shortage risk is moderate ({summary.shortage_risk:.2f}).")

            if availability.substitutes.status == "ok" and availability.substitutes.items:
                top = [s.medicine_name for s in availability.substitutes.items[:3]]
                facts.append(f"Top substitutes by availability and price: {', '.join(top)}.")

        # Drug knowledge
        if drug is not None and not isinstance(drug, dict) and drug.resolved_name:
            if drug.uses:
                facts.append(f"Common uses: {', '.join(drug.uses[:4])}.")
            if drug.side_effects:
                top_effects = ", ".join(
                    f"{se.effect} ({se.frequency})" for se in drug.side_effects[:4]
                )
                facts.append(f"Notable side effects: {top_effects}.")
            if drug.contraindications:
                facts.append(
                    "Contraindications include: " + ", ".join(drug.contraindications[:4]) + "."
                )
            if drug.warnings:
                facts.append("Key warnings: " + " ".join(drug.warnings[:2]))
            if drug.prescription_required:
                facts.append("This medicine typically requires a prescription.")

        # Interactions
        if interactions is not None and not isinstance(interactions, dict):
            if interactions.interaction_count > 0:
                head = interactions.interactions[0]
                facts.append(
                    f"Interaction alert: {head.medicine_a} + {head.medicine_b} "
                    f"is graded {head.severity}. {head.recommendation or ''}".strip()
                )
                if interactions.interaction_count > 1:
                    facts.append(
                        f"Total interactions detected across the medicine set: "
                        f"{interactions.interaction_count} (highest severity: "
                        f"{interactions.highest_severity})."
                    )
            if interactions.unresolved:
                facts.append(
                    "Could not identify these medicines for interaction checks: "
                    + ", ".join(interactions.unresolved)
                    + "."
                )

        facts.append(
            "This is reference and operational data only. Apply the application's "
            "own safety policy before responding to the user."
        )
        return facts
