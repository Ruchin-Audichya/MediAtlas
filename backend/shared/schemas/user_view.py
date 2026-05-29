"""End-user-centric response contracts.

Most consumer apps drown users in raw structured data. This module defines a
purposely small, ordered shape that prioritizes the questions a real user has:

  1. Can I get it nearby?
  2. If not, what else works?
  3. Is it safe for me to take?
  4. What should I expect (common side effects)?

The view is built deterministically from the AI context packet — nothing new
is invented. Consumers can render this directly without applying their own
ranking heuristics for the most common case.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

UrgencyLevel = Literal["low", "medium", "high"]


class UserCentricPharmacy(BaseModel):
    """The compact pharmacy shape we show to a user."""

    name: str | None = None
    city: str | None = None
    distance_km: float | None = None
    stock: int = 0
    price: float | None = None
    delivery_available: bool = False
    note: str | None = None


class UserCentricAlternative(BaseModel):
    medicine: str
    why: str
    available_nearby: bool = False


class UserCentricView(BaseModel):
    """Priority-ordered, render-ready view for the end user.

    Ordering matters: in a chat-style render, a consumer can step through
    fields top-to-bottom and emit only the ones that are non-empty.
    """

    schema_version: int = 1
    generated_at: datetime
    medicine: str | None = None
    one_liner: str

    # Section 1: availability
    available_nearby: bool = False
    best_pharmacy: UserCentricPharmacy | None = None
    nearby_pharmacies: list[UserCentricPharmacy] = Field(default_factory=list)

    # Section 2: alternatives (only when relevant)
    alternatives: list[UserCentricAlternative] = Field(default_factory=list)

    # Section 3: safety (compact and prioritized — not the full monograph)
    must_know_warnings: list[str] = Field(default_factory=list)
    common_side_effects: list[str] = Field(default_factory=list)
    interaction_alert: str | None = None
    interaction_urgency: UrgencyLevel | None = None
    prescription_required: bool = False

    # Section 4: forecast (only when actionable)
    shortage_warning: str | None = None

    # Section 5: structured tip + closing disclaimer.
    tip: str | None = None
    disclaimer: str = (
        "Information shown is reference data. Always confirm dosing and safety "
        "with a qualified medical professional."
    )
