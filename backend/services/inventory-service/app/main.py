from contextlib import asynccontextmanager

from fastapi import FastAPI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.api.v1.inventory import router as inventory_router
from shared.core.errors import install_error_handlers, install_request_context
from shared.core.health import install_health_routes
from shared.db.mongo import mongo_manager
from shared.observability.metrics import instrument_fastapi
from shared.security.rate_limit import limiter


@asynccontextmanager
async def lifespan(app: FastAPI):
    mongo_manager.connect()
    await mongo_manager.ensure_indexes()
    yield
    await mongo_manager.close()


app = FastAPI(
    title="MediAtlas Inventory Service",
    version="0.1.0",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)
install_request_context(app, service_name="inventory-service")
install_error_handlers(app, service_name="inventory-service")
install_health_routes(app, service_name="inventory-service")
instrument_fastapi(app, service_name="inventory-service")
app.include_router(inventory_router, prefix="/api/v1")
