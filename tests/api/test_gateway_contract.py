from tests.conftest import load_service_module

app = load_service_module("gateway-service", "app.main").app


def test_gateway_exposes_required_routes() -> None:
    paths = {route.path for route in app.routes}
    assert "/api/v1/pharmacies/nearby" in paths
    assert "/api/v1/inventory" in paths
    assert "/api/v1/forecast" in paths
    assert "/api/v1/substitute" in paths
    assert "/api/v1/availability" in paths
    assert "/api/v1/medicine/search" in paths
    assert "/api/v1/medicine/resolve" in paths
    assert "/api/v1/medicine/brands" in paths
    assert "/api/v1/medicine/brands/by-ingredient" in paths
    assert "/api/v1/drug/info" in paths
    assert "/api/v1/drug/interactions" in paths
    assert "/api/v1/drug/safety" in paths
    assert "/api/v1/drug/combination" in paths
    assert "/api/v1/drug/facts" in paths
    assert "/api/v1/drug/graph" in paths
    assert "/api/v1/pharmacy/ranking" in paths
    assert "/api/v1/ai/context" in paths
    assert "/api/v1/ai/context/user-view" in paths
    assert "/api/v1/stock-alerts" in paths
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/webhooks/register" in paths
    assert "/api/v1/events/stream" in paths
    assert "/api/v1/tenants" in paths
    assert "/api/v1/tenants/{tenant_id}/keys" in paths
    assert "/api/v1/tenants/{tenant_id}/keys/{key_id}" in paths
    assert "/health" in paths
    assert "/readiness" in paths
