from contextlib import asynccontextmanager

from fastapi import FastAPI
from slowapi.middleware import SlowAPIMiddleware

from app.api.v1.aliases import router as aliases_router
from app.api.v1.auth import router as auth_router
from app.api.v1.routes import router
from app.api.v1.tenants import router as tenants_router
from app.api.v1.webhooks import router as webhooks_router
from shared.core.errors import install_error_handlers, install_request_context
from shared.core.config import get_settings
from shared.core.health import install_health_routes
from shared.db.mongo import mongo_manager
from shared.observability.metrics import instrument_fastapi
from shared.security.rate_limit import limiter


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings().validate_runtime_secrets()
    mongo_manager.connect()
    await mongo_manager.ensure_indexes()
    yield
    await mongo_manager.close()


app = FastAPI(
    title="MediAtlas API Gateway",
    version="1.0.0",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
install_request_context(app, service_name="gateway-service")
# install_error_handlers also registers the RateLimitExceeded handler so the
# 429 response carries the X-Client-conditional envelope and Retry-After.
install_error_handlers(app, service_name="gateway-service")
install_health_routes(app, service_name="gateway-service")
instrument_fastapi(app, service_name="gateway-service")
app.include_router(router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(webhooks_router, prefix="/api/v1")
app.include_router(aliases_router, prefix="/api/v1")
app.include_router(tenants_router, prefix="/api/v1")
