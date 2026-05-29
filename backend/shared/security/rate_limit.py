from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request


def rate_limit_key(request: Request) -> str:
    """Rate-limit key that prefers tenant > authenticated subject > IP.

    Multi-tenant precedence rules:

    1. **Tenant id** if the request was authenticated by an API key. This
       means every key belonging to one tenant shares one budget — the
       expected billing/quota unit — so a noisy tenant can't starve quiet ones.
    2. **JWT subject** for human users. One bucket per logged-in user.
    3. **Client IP** as a last resort for unauthenticated calls.

    Tokens are NOT verified here (auth runs later in the dependency chain);
    we only read the values for bucketing. A forged token still fails
    authorization downstream, so this cannot grant extra access.
    """
    tenant_id = getattr(request.state, "tenant_id", None)
    if tenant_id:
        return f"tnt:{tenant_id}"

    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth.removeprefix("Bearer ").strip()
        subject = _unverified_subject(token)
        if subject:
            return f"sub:{subject}"
    return f"ip:{get_remote_address(request)}"


def _unverified_subject(token: str) -> str | None:
    import base64
    import binascii
    import json

    try:
        payload_segment = token.split(".")[1]
        padding = "=" * (-len(payload_segment) % 4)
        decoded = base64.urlsafe_b64decode(payload_segment + padding)
        claims = json.loads(decoded)
        subject = claims.get("sub")
        return str(subject) if subject else None
    except (IndexError, ValueError, binascii.Error, json.JSONDecodeError):
        return None


limiter = Limiter(key_func=rate_limit_key)

