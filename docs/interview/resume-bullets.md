# Resume Bullets

- Built MediAtlas, a real-time pharmacy intelligence platform simulating 10,000 pharmacies and 100,000+ inventory records with FastAPI, MongoDB, Redis Streams, PostgreSQL, and React.
- Implemented event-driven inventory simulation with disease outbreaks, demand spikes, supplier delays, safety-stock restocking, low-stock alerts, and webhook notifications.
- Designed typo-tolerant medicine intelligence with aliases, symptom-to-medicine mapping, generic-to-brand mapping, substitute scoring, and demand forecasting.
- Added production readiness features including JWT auth, role-based access control, Redis caching, Prometheus metrics, Grafana dashboards, Docker Compose, Locust load tests, and an external Python SDK.
- Created warehouse raw, clean, and feature layers with Airflow-ready SQL transformations for demand forecasting and analytics.


## Integration & Hardening

- Designed a composed `/availability` API that resolves a free-text medicine and concurrently returns nearby inventory, substitutes, and demand forecast with a machine-readable summary, collapsing four client round trips into one while keeping per-section graceful degradation.
- Eliminated a microservice test-isolation defect (top-level `app` package collision) and grew the suite to 27 passing unit/contract tests covering ranking, composition, and security guards.
- Hardened production posture with a fail-fast JWT-secret startup guard for production-like environments and per-subject (not IP-only) rate limiting.
- Authored ecosystem audit, MediFast integration contract, dataset/quality strategy, and a startup-scale roadmap defining clean service boundaries between a conversational brain and a pharmacy world model.
