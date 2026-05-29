from time import perf_counter

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest


REQUEST_COUNT = Counter(
    "mediatlas_http_requests_total",
    "Total HTTP requests",
    ["service", "method", "path", "status"],
)
REQUEST_LATENCY = Histogram(
    "mediatlas_http_request_latency_seconds",
    "HTTP request latency",
    ["service", "method", "path"],
)
EVENT_THROUGHPUT = Counter(
    "mediatlas_stream_events_total",
    "Redis stream events processed",
    ["service", "event_type", "status"],
)
CACHE_EVENTS = Counter(
    "mediatlas_cache_events_total",
    "Cache hits and misses",
    ["service", "cache_name", "result"],
)
INVENTORY_UPDATES = Counter(
    "mediatlas_inventory_updates_total",
    "Inventory updates emitted by the simulation",
    ["city", "medicine", "update_type"],
)
FAILED_EVENTS = Counter(
    "mediatlas_failed_events_total",
    "Failed stream or webhook events",
    ["service", "event_type"],
)
FORECAST_ACCURACY = Histogram(
    "mediatlas_forecast_mape",
    "Forecast MAPE observations",
    ["model_name"],
    buckets=(2, 5, 8, 10, 15, 20, 30, 50),
)
ACTIVE_USERS = Counter(
    "mediatlas_active_user_requests_total",
    "Authenticated requests by role",
    ["role"],
)
TENANT_REQUESTS = Counter(
    "mediatlas_tenant_requests_total",
    "Authenticated requests by tenant and auth type",
    ["tenant_id", "auth_type", "outcome"],
)


def instrument_fastapi(app: FastAPI, service_name: str) -> None:
    @app.middleware("http")
    async def metrics_middleware(request: Request, call_next):
        start = perf_counter()
        response = await call_next(request)
        path = request.url.path
        REQUEST_COUNT.labels(service_name, request.method, path, response.status_code).inc()
        REQUEST_LATENCY.labels(service_name, request.method, path).observe(perf_counter() - start)
        tenant_id = getattr(request.state, "tenant_id", None)
        if tenant_id:
            outcome = "ok" if 200 <= response.status_code < 400 else "error"
            auth_type = getattr(request.state, "auth_type", "api_key")
            TENANT_REQUESTS.labels(tenant_id, auth_type, outcome).inc()
        return response

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
