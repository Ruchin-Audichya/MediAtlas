"""Tenant + API key contracts.

A *tenant* is a registered consumer of the MediAtlas platform (e.g. MediFast,
a partner pharmacy chain, a research project). Each tenant owns one or more
API keys and may have plan-level overrides such as a custom rate limit.

The plaintext API key value is returned **once**, at mint time, and never
stored or echoed back. We store only its sha256 fingerprint and a short
non-secret prefix used for display in admin UIs and logs.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from shared.models.enums import UserRole


class TenantStatus:
    ACTIVE = "active"
    SUSPENDED = "suspended"


class Tenant(BaseModel):
    id: str
    name: str
    contact_email: EmailStr
    status: str = TenantStatus.ACTIVE
    plan: str = "free"
    rate_limit_override: str | None = None
    created_at: datetime


class TenantCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    contact_email: EmailStr
    plan: str = "free"
    rate_limit_override: str | None = None


class ApiKeyPublic(BaseModel):
    """API key as it is safe to display.

    ``prefix`` is the first 8 characters of the key for visual identification
    in dashboards and audit logs. It is NOT a secret. The full plaintext key
    is only ever returned in :class:`ApiKeyMintResponse`.
    """

    id: str
    tenant_id: str
    name: str
    role: UserRole
    prefix: str
    fingerprint: str
    active: bool
    last_used_at: datetime | None = None
    created_at: datetime
    revoked_at: datetime | None = None


class ApiKeyMintRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    role: UserRole = UserRole.SERVICE


class ApiKeyMintResponse(BaseModel):
    """Returned exactly once at key creation. ``key`` is the only path to it."""

    key: str
    api_key: ApiKeyPublic
