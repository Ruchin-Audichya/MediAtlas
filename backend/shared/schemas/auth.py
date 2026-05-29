from pydantic import BaseModel, EmailStr, Field

from shared.models.enums import UserRole


class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = UserRole.CONSUMER
    pharmacy_id: str | None = None


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: UserRole


class UserPublic(BaseModel):
    id: str
    email: EmailStr
    role: UserRole
    pharmacy_id: str | None = None



class WhoAmIResponse(BaseModel):
    """Identity echo for the credential presented on the request.

    For service-key callers, ``key_name`` and ``fingerprint`` are populated so
    the consumer can confirm end-to-end which key the gateway resolved their
    bearer token to. ``fingerprint`` is the canonical ``sha256:<hex>`` form.
    For user-JWT callers both fields are null.
    """

    auth_type: str
    subject: str
    role: UserRole
    key_name: str | None = None
    fingerprint: str | None = None
    schema_version: int = 1
