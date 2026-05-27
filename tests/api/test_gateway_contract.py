import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[2] / "backend" / "services" / "gateway-service"
if str(SERVICE_ROOT) not in sys.path:
    sys.path.append(str(SERVICE_ROOT))

from app.main import app


def test_gateway_exposes_required_routes() -> None:
    paths = {route.path for route in app.routes}
    assert "/api/v1/pharmacies/nearby" in paths
    assert "/api/v1/inventory" in paths
    assert "/api/v1/forecast" in paths
    assert "/api/v1/substitute" in paths
    assert "/api/v1/medicine/search" in paths
    assert "/api/v1/medicine/resolve" in paths
    assert "/api/v1/stock-alerts" in paths
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/webhooks/register" in paths
    assert "/api/v1/events/stream" in paths
    assert "/health" in paths
    assert "/readiness" in paths
