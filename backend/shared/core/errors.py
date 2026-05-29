import logging
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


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
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "status": "error",
                "service": service_name,
                "request_id": getattr(request.state, "request_id", None),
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
        return JSONResponse(
            status_code=422,
            content={
                "status": "error",
                "service": service_name,
                "request_id": getattr(request.state, "request_id", None),
                "error": {
                    "type": "validation_error",
                    "message": "Request validation failed",
                    "details": exc.errors(),
                },
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "unhandled_request_error",
            extra={
                "service": service_name,
                "request_id": getattr(request.state, "request_id", None),
                "path": request.url.path,
            },
        )
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "service": service_name,
                "request_id": getattr(request.state, "request_id", None),
                "error": {
                    "type": "internal_error",
                    "message": "Internal service error",
                },
            },
        )

