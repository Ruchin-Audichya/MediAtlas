from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from shared.core.config import get_settings
from shared.models.enums import UserRole
from shared.observability.metrics import ACTIVE_USERS
from shared.security import service_keys

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def create_token(subject: str, role: UserRole, token_type: str, expires_delta: timedelta) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "role": role.value,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_access_token(subject: str, role: UserRole) -> str:
    settings = get_settings()
    return create_token(
        subject=subject,
        role=role,
        token_type="access",
        expires_delta=timedelta(minutes=settings.access_token_minutes),
    )


def create_refresh_token(subject: str, role: UserRole) -> str:
    settings = get_settings()
    return create_token(
        subject=subject,
        role=role,
        token_type="refresh",
        expires_delta=timedelta(days=settings.refresh_token_days),
    )


def decode_token(token: str, expected_type: str = "access") -> dict:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        ) from exc
    if payload.get("type") != expected_type:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type",
        )
    return payload


async def get_current_claims(
    request: Request,
    token: Annotated[str, Depends(oauth2_scheme)],
) -> dict:
    """Authenticate the caller, accepting JWT, env service key, or DB API key.

    The same ``Authorization: Bearer <token>`` header carries every form. We
    try them in cheapest-first order:

    1. JWT — common path for human users.
    2. Env-CSV service key (``MEDIATLAS_SERVICE_KEYS``) — bootstrap path that
       lets the platform run before any tenant exists in the DB.
    3. DB-backed API key (``api_keys`` collection) — the multi-tenant path.

    On a successful match we stash identity bits on ``request.state`` so
    middlewares (request context, rate limit, metrics) can read them without
    re-doing the lookup.
    """
    try:
        claims = decode_token(token, expected_type="access")
        claims["auth_type"] = "jwt"
        return claims
    except HTTPException:
        # Fall through to key verification below.
        pass

    matched = service_keys.verify(token)
    if matched is not None:
        request.state.key_fingerprint = matched.fingerprint_hex
        request.state.key_name = matched.name
        request.state.tenant_id = f"env:{matched.name}"
        return {
            "sub": matched.name,
            "role": matched.role.value,
            "type": "service_key",
            "auth_type": "service_key",
            "key_name": matched.name,
            "fingerprint": matched.fingerprint_hex,
            "tenant_id": f"env:{matched.name}",
        }

    db_match = await _verify_db_api_key(token)
    if db_match is not None:
        request.state.key_fingerprint = db_match["fingerprint_hex"]
        request.state.key_name = db_match["name"]
        request.state.tenant_id = db_match["tenant_id"]
        request.state.api_key_id = db_match["_id"]
        return {
            "sub": db_match["tenant_id"],
            "role": db_match["role"],
            "type": "api_key",
            "auth_type": "api_key",
            "key_name": db_match["name"],
            "key_id": db_match["_id"],
            "fingerprint": db_match["fingerprint_hex"],
            "tenant_id": db_match["tenant_id"],
        }

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication token",
    )


async def _verify_db_api_key(token: str) -> dict | None:
    """Look up a presented bearer token in the ``api_keys`` collection.

    Imported lazily so this module stays usable in tests and tooling that
    don't have Mongo configured. Network errors degrade to ``None`` (not
    authenticated) rather than 5xx, so a brief Mongo blip cannot become a
    platform-wide auth outage when the env-CSV path is also configured.
    """
    if not token:
        return None
    try:
        from shared.db.mongo import mongo_manager
        from shared.repositories.tenant_repository import TenantRepository
        from shared.security.service_keys import fingerprint_of
    except Exception:  # noqa: BLE001
        return None
    try:
        repo = TenantRepository(mongo_manager.db)
        doc = await repo.find_key_by_fingerprint(fingerprint_of(token))
    except Exception:  # noqa: BLE001
        return None
    if doc is None or not doc.get("active"):
        return None
    # Fire-and-forget last-used touch; failures don't affect auth.
    try:
        from shared.db.mongo import mongo_manager  # re-import scoped for clarity
        await TenantRepository(mongo_manager.db).touch_key(doc["_id"])
    except Exception:  # noqa: BLE001
        pass
    return doc


def require_roles(*roles: UserRole):
    """Dependency that enforces the caller's role is in ``roles``.

    Policy: any endpoint that grants ``UserRole.CONSUMER`` also implicitly
    grants ``UserRole.SERVICE``. Consumer is the broadest read role, and
    service principals (machine-to-machine consumers like MediFast) need the
    same read surface. Privileged-only endpoints that omit Consumer remain
    closed to services unless they list Service explicitly.
    """
    allowed = {role.value for role in roles}
    if UserRole.CONSUMER.value in allowed:
        allowed.add(UserRole.SERVICE.value)

    async def dependency(claims: Annotated[dict, Depends(get_current_claims)]) -> dict:
        if claims.get("role") not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        ACTIVE_USERS.labels(claims["role"]).inc()
        return claims

    return dependency
