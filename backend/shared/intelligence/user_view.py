"""End-user-centric view assembler.

Translates a sophisticated ``AIContextPacket`` into a compact, render-ready
``UserCentricView``. This is the answer to the "don't overwhelm the user"
requirement: a consumer that just wants to display a clean, prioritized
chat-style answer can render the result of this assembler directly without
applying its own ranking heuristics.

The assembler is deterministic and side-effect free — it reads the packet
and returns the view. It never invents facts and never adds wording beyond
short, structural sentences derived from the data.
"""

from __future__ import annotations

from shared.schemas.ai_context import AIContextPacket
from shared.schemas.common import utc_now
from shared.schemas.user_view import (
    UserCentricAlternative,
    UserCentricPharmacy,
    UserCentricView,
    UrgencyLevel,
)


_SEVERITY_TO_URGENCY: dict[str, UrgencyLevel] = {
    "minor": "low",
    "moderate": "medium",
    "major": "high",
}


def _format_pharmacy_note(distance_km: float | None, stock: int) -> str | None:
    if stock <= 0:
        return "currently out of stock"
    if distance_km is None:
        return f"{stock} units in stock"
    return f"{stock} units, {distance_km:.1f} km away"


def _one_liner(packet: AIContextPacket) -> str:
    name = packet.medicine.resolved_name
    if not name:
        return "We could not confidently identify the medicine."
    summary = packet.summary
    if summary.available_nearby:
        if summary.best_pharmacy_name and summary.nearest_distance_km is not None:
            return (
                f"{name} is available nearby at {summary.best_pharmacy_name} "
                f"({summary.nearest_distance_km:.1f} km)."
            )
        return f"{name} is available at nearby pharmacies."
    return f"{name} is not available at the pharmacies we checked nearby."


def _safe_warnings(packet: AIContextPacket, *, limit: int = 3) -> list[str]:
    if packet.drug is None or not packet.drug.warnings:
        return []
    return [w.strip().rstrip(".") + "." for w in packet.drug.warnings[:limit]]


def _common_side_effects(packet: AIContextPacket, *, limit: int = 4) -> list[str]:
    if packet.drug is None or not packet.drug.side_effects:
        return []
    out: list[str] = []
    for effect in packet.drug.side_effects:
        if effect.frequency in {"common", "uncommon"}:
            out.append(f"{effect.effect} ({effect.frequency})")
        if len(out) >= limit:
            break
    return out


def _alternatives(packet: AIContextPacket, *, limit: int = 3) -> list[UserCentricAlternative]:
    if packet.availability is None or not packet.availability.substitutes.items:
        return []
    out: list[UserCentricAlternative] = []
    for sub in packet.availability.substitutes.items[:limit]:
        why_parts: list[str] = []
        if sub.availability_score >= 0.6:
            why_parts.append("good local availability")
        if sub.price_score >= 0.7:
            why_parts.append("similarly priced")
        if sub.side_effect_similarity >= 0.6:
            why_parts.append("similar side effect profile")
        why = "; ".join(why_parts) or "ranked alternative"
        out.append(
            UserCentricAlternative(
                medicine=sub.medicine_name,
                why=why,
                available_nearby=sub.nearby_stock > 0,
            )
        )
    return out


def _interaction_alert(packet: AIContextPacket) -> tuple[str | None, UrgencyLevel | None]:
    if packet.interactions is None or packet.interactions.interaction_count == 0:
        return None, None
    head = packet.interactions.interactions[0]
    severity = head.severity
    text = (
        f"{head.medicine_a} + {head.medicine_b} can interact ({severity}). "
        f"{head.recommendation or ''}"
    ).strip()
    return text, _SEVERITY_TO_URGENCY.get(severity)


def _shortage_warning(packet: AIContextPacket) -> str | None:
    risk = packet.summary.shortage_risk
    if risk >= 0.70:
        return "Demand is rising; consider buying soon or asking about restocking."
    if risk >= 0.45:
        return "Stock pressure is moderate over the next few days."
    return None


def _nearby_pharmacies(packet: AIContextPacket, *, limit: int = 3) -> list[UserCentricPharmacy]:
    if packet.availability is None or not packet.availability.inventory.items:
        return []
    out: list[UserCentricPharmacy] = []
    for item in packet.availability.inventory.items[:limit]:
        out.append(
            UserCentricPharmacy(
                name=item.pharmacy.name if item.pharmacy else None,
                city=item.pharmacy.city if item.pharmacy else None,
                distance_km=item.distance_km,
                stock=item.stock,
                price=item.price,
                delivery_available=bool(item.pharmacy and item.pharmacy.delivery_available),
                note=_format_pharmacy_note(item.distance_km, item.stock),
            )
        )
    return out


def _best_pharmacy(packet: AIContextPacket) -> UserCentricPharmacy | None:
    summary = packet.summary
    if not summary.available_nearby or not summary.best_pharmacy_id:
        return None
    nearby = _nearby_pharmacies(packet, limit=10)
    if not nearby:
        return UserCentricPharmacy(
            name=summary.best_pharmacy_name,
            distance_km=summary.nearest_distance_km,
            stock=summary.max_stock_nearby,
        )
    return nearby[0]


def _tip(packet: AIContextPacket) -> str | None:
    drug = packet.drug
    if drug and drug.dosing_note:
        return drug.dosing_note
    if drug and drug.prescription_required:
        return "This medicine typically requires a prescription — please consult a pharmacist."
    return None


def build_user_view(packet: AIContextPacket) -> UserCentricView:
    """Translate an ``AIContextPacket`` into a compact, render-ready view."""
    alert, urgency = _interaction_alert(packet)
    return UserCentricView(
        generated_at=utc_now(),
        medicine=packet.medicine.resolved_name,
        one_liner=_one_liner(packet),
        available_nearby=packet.summary.available_nearby,
        best_pharmacy=_best_pharmacy(packet),
        nearby_pharmacies=_nearby_pharmacies(packet),
        alternatives=_alternatives(packet),
        must_know_warnings=_safe_warnings(packet),
        common_side_effects=_common_side_effects(packet),
        interaction_alert=alert,
        interaction_urgency=urgency,
        prescription_required=bool(packet.drug and packet.drug.prescription_required),
        shortage_warning=_shortage_warning(packet),
        tip=_tip(packet),
    )
