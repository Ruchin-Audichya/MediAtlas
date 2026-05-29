from fastapi import APIRouter, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from shared.db.mongo import get_mongo_db
from shared.models.enums import UserRole
from shared.repositories.user_repository import UserRepository
from shared.schemas.auth import (
    RefreshTokenRequest,
    TokenResponse,
    UserLoginRequest,
    UserPublic,
    UserRegisterRequest,
    WhoAmIResponse,
)
from shared.security.auth import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_claims,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
async def register_user(
    request: UserRegisterRequest,
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> UserPublic:
    if request.role == UserRole.PHARMACY and not request.pharmacy_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="pharmacy_id is required for Pharmacy users",
        )
    repository = UserRepository(db)
    try:
        user = await repository.create_user(
            email=request.email,
            password_hash=hash_password(request.password),
            role=request.role,
            pharmacy_id=request.pharmacy_id,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already exists",
        ) from exc
    return UserPublic(
        id=user["_id"],
        email=user["email"],
        role=UserRole(user["role"]),
        pharmacy_id=user.get("pharmacy_id"),
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    request: UserLoginRequest,
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> TokenResponse:
    repository = UserRepository(db)
    user = await repository.find_by_email(request.email)
    if user is None or not verify_password(request.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    role = UserRole(user["role"])
    return TokenResponse(
        access_token=create_access_token(user["_id"], role),
        refresh_token=create_refresh_token(user["_id"], role),
        role=role,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    request: RefreshTokenRequest,
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> TokenResponse:
    claims = decode_token(request.refresh_token, expected_type="refresh")
    repository = UserRepository(db)
    user = await repository.find_by_id(claims["sub"])
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    role = UserRole(user["role"])
    access = create_access_token(user["_id"], role)
    refresh = create_refresh_token(user["_id"], role)
    return TokenResponse(access_token=access, refresh_token=refresh, role=role)


@router.get("/whoami", response_model=WhoAmIResponse)
async def whoami(claims: dict = Depends(get_current_claims)) -> WhoAmIResponse:
    """Echo the principal bound to the presented credential.

    For service-key callers this returns ``key_name`` and ``fingerprint``
    (sha256 hex of the plaintext key, ``sha256:`` prefixed) so the consumer
    can confirm end-to-end that they are using the key MediAtlas thinks they
    are. For user-JWT callers ``key_name``/``fingerprint`` are null.
    """
    auth_type = claims.get("auth_type", "jwt")
    fingerprint_hex = claims.get("fingerprint") if auth_type in {"service_key", "api_key"} else None
    return WhoAmIResponse(
        auth_type=auth_type,
        subject=claims.get("sub", ""),
        role=UserRole(claims["role"]),
        key_name=claims.get("key_name") if auth_type in {"service_key", "api_key"} else None,
        fingerprint=f"sha256:{fingerprint_hex}" if fingerprint_hex else None,
    )
