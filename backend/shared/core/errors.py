import logging
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# MediFast / external-consumer error envelope
# ---------------------------------------------------------------------------
# When ``X-Client: medifast`` (or any non-empty ``X-Client`` header) is
# present, error responses use a flat envelope shape locked in the
# integration handshake:
#
#   { "error": { "code": "<CODE>", "message": "...", "request_id": "..." } }
#
# Codes are stable and form the public contract:
_CODE_BY_STATUS: dict[int, str] = {
    status.HTTP_400_BAD_REQUEST: "VALIDATION",
    status.HTTP_401_UNAUTHORIZED: "AUTH",
    status.HTTP_403_FORBIDDEN: "FORBIDDEN",
    status.HTTP_404_NOT_FOUND: "NOT_FOUND",
    status.HTTP_409_CONFLICT: "VALIDATION",
    status.HTTP_422_UNPROCESSABLE_ENTITY: "VALIDATION",
    status.HTTP_429_TOO_MANY_REQUESTS: "RATE_LIMITED",
    status.HTTP_502_BAD_GATEWAY: "UPSTREAM",
    status.HTTP_503_SERVICE_UNAVAILABLE: "UPSTREAM",
    status.HTTP_504_GATEWAY_TIMEOUT: "UPSTREAM",
}


def _is_external_client(request: Request) -> bool:
    """True when the caller advertises an ``X-Client`` header (e.g. medifast).

    Any non-empty value flips the envelope. We do not gate this on a specific
    name so future external consumers get the same shape without code change;
    internal callers (no header) keep the original verbose envelope used by
    the operations console and SDK.
    """
    return bool((request.headers.get("X-Client") or "").strip())


def _envelope_for_external(
    *,
    status_code: int,
    message: str,
    request_id: str | None,
    code_override: str | None = None,
) -> dict:
    code = code_override or _CODE_BY_STATUS.get(status_code, "INTERNAL")
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
        }
    }


def install_request_context(app: FastAPI, service_name: str) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid4()))
        start = perf_counter()
        request.state.request_id = request_id
        request.state.client = request.headers.get("X-Client")
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Service-Name"] = service_name
        response.headers["X-Response-Time-ms"] = str(round((perf_counter() - start) * 1000, 2))
        # When the caller authenticated with a service key, echo the bound key
        # fingerprint so the consumer can confirm end-to-end which key the
        # gateway resolved their token to. Set in the auth dependency.
        fingerprint = getattr(request.state, "key_fingerprint", None)
        if fingerprint:
            response.headers["X-Key-Fingerprint"] = f"sha256:{fingerprint}"
        return response


def install_error_handlers(app: FastAPI, service_name: str) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        if _is_external_client(request):
            return JSONResponse(
                status_code=exc.status_code,
                content=_envelope_for_external(
                    status_code=exc.status_code,
                    message=str(exc.detail),
                    request_id=request_id,
                ),
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "status": "error",
                "service": service_name,
                "request_id": request_id,
                "error": {
                    "type": "http_error",
                    "message": exc.detail,
                },
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        if _is_external_client(request):
            # Surface the first error message to keep the envelope flat; full
            # validator output is still logged on this side for debugging.
            errors = exc.errors()
            primary = errors[0]["msg"] if errors else "Request validation failed"
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content=_envelope_for_external(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    message=primary,
                    request_id=request_id,
                ),
            )
        return JSONResponse(
            status_code=422,
            content={
                "status": "error",
                "service": service_name,
                "request_id": request_id,
                "error": {
                    "type": "validation_error",
                    "message": "Request validation failed",
                    "details": exc.errors(),
                },
            },
        )

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        retry_after = getattr(exc, "retry_after", None)
        headers: dict[str, str] = {}
        if retry_after is not None:
            headers["Retry-After"] = str(int(retry_after))
        if _is_external_client(request):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content=_envelope_for_external(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    message=str(getattr(exc, "detail", "Rate limit exceeded")),
                    request_id=request_id,
                ),
                headers=headers,
            )
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "status": "error",
                "service": service_name,
                "request_id": request_id,
                "error": {
                    "type": "rate_limited",
                    "message": str(getattr(exc, "detail", "Rate limit exceeded")),
                },
            },
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.exception(
            "unhandled_request_error",
            extra={
                "service": service_name,
                "request_id": request_id,
                "path": request.url.path,
            },
        )
        if _is_external_client(request):
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content=_envelope_for_external(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    message="Internal service error",
                    request_id=request_id,
                ),
            )
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "service": service_name,
                "request_id": request_id,
                "error": {
                    "type": "internal_error",
                    "message": "Internal service error",
                },
            },
        )

