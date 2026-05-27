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

