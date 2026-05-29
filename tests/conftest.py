"""Shared test fixtures and helpers.

Each MediAtlas microservice defines its own top-level ``app`` package (so that
each container can run ``uvicorn app.main:app`` from its own working directory).
That is correct for runtime isolation but means a single pytest process cannot
naively import two different services' ``app`` packages: the first import wins
and caches ``app`` in ``sys.modules``.

``load_service_module`` purges any cached ``app`` package before switching the
service root onto ``sys.path``, so service-scoped tests can each import their own
service safely regardless of collection order.
"""

from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
SERVICES_ROOT = BACKEND_ROOT / "services"


def load_service_module(service_path: str, dotted_module: str) -> ModuleType:
    """Import ``dotted_module`` from the microservice located at ``service_path``.

    Args:
        service_path: service directory name under ``backend/services``,
            e.g. ``"gateway-service"``.
        dotted_module: dotted module path rooted at the service ``app`` package,
            e.g. ``"app.simulator.inventory_generator"``.
    """
    service_root = SERVICES_ROOT / service_path
    if not service_root.exists():
        raise FileNotFoundError(f"service root not found: {service_root}")
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    resolved = str(service_root)
    if resolved in sys.path:
        sys.path.remove(resolved)
    sys.path.insert(0, resolved)
    return import_module(dotted_module)
