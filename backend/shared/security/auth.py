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
    """Authenticate the caller, accepting either a user JWT or a service key.

    The same ``Authorization: Bearer <token>`` header carries either form.
    JWT is tried first (the common path for human users); on failure we fall
    back to the service-key registry so machine consumers like MediFast can
    use the same header without any client-side branching.

    On a successful service-key match we stash ``key_fingerprint`` and
    ``key_name`` on ``request.state`` so the request-context middleware can
    surface ``X-Key-Fingerprint`` on the response without re-doing the lookup.
    """
    try:
        claims = decode_token(token, expected_type="access")
        claims["auth_type"] = "jwt"
        return claims
    except HTTPException:
        # Fall through to service-key verification below.
        pass

    matched = service_keys.verify(token)
    if matched is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        )

    request.state.key_fingerprint = matched.fingerprint
    request.state.key_name = matched.name
    return {
        "sub": matched.name,
        "role": matched.role.value,
        "type": "service_key",
        "auth_type": "service_key",
        "key_name": matched.name,
        "fingerprint": matched.fingerprint,
    }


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
