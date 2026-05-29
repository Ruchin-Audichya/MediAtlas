from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from shared.db.mongo import mongo_manager


def install_health_routes(app: FastAPI, service_name: str) -> None:
    @app.get("/health", include_in_schema=False)
    async def health() -> dict:
        return {
            "service": service_name,
            "status": "ok",
            "timestamp": datetime.now(UTC).isoformat(),
        }

    @app.get("/api/health", tags=["health"])
    async def health_short() -> dict:
        """Compact health alias matching the integration handshake contract.

        MediFast and other external consumers wire their health probe against
        ``/api/health`` rather than the bare ``/health`` route. Reports
        gateway-level readiness only; the dependency-aware check remains at
        ``/readiness``.
        """
        return {
            "status": "healthy",
            "version": app.version,
            "deps": {"gateway": "ok"},
            "timestamp": datetime.now(UTC).isoformat(),
        }

    @app.get("/status", include_in_schema=False)
    async def status() -> dict:
        return {
            "service": service_name,
            "status": "running",
            "version": app.version,
            "timestamp": datetime.now(UTC).isoformat(),
        }

    @app.get("/readiness", include_in_schema=False)
    async def readiness() -> JSONResponse:
        checks = {"mongo": "unknown"}
        ready = True
        try:
            await mongo_manager.db.command("ping")
            checks["mongo"] = "ok"
        except Exception as exc:
            checks["mongo"] = f"unavailable: {exc.__class__.__name__}"
            ready = False
        return JSONResponse(
            status_code=200 if ready else 503,
            content={
                "service": service_name,
                "ready": ready,
                "checks": checks,
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )

