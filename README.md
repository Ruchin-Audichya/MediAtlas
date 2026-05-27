# MediAtlas

Real-Time Pharmacy Intelligence & Inventory Network

MediAtlas is an infrastructure-grade pharmacy intelligence system. It simulates a realistic pharmacy ecosystem, tracks live medicine stock, forecasts demand, detects shortages, recommends substitutes, emits operational events, and exposes secure APIs that any external product can consume.

It is designed as a resume-grade backend, ML, AI-infrastructure, and data engineering project. Recruiters can understand the product quickly; engineers can inspect real system design choices.

## Why It Exists

Real pharmacy APIs are hard to access, but modern healthcare products still need inventory intelligence:

- Which nearby pharmacies have a medicine?
- Is stock likely to run out?
- What substitutes are available?
- How do outbreaks and seasons change demand?
- How can an external AI system safely consume this infrastructure?

MediAtlas answers those questions with synthetic but production-shaped data and services.

## Problems Solved

- Simulates 10,000 pharmacies and 100,000+ inventory records.
- Normalizes medicine names, aliases, symptoms, and typos.
- Returns rich inventory intelligence for external AI systems: stock, pharmacy, distance, price, confidence, forecast risk, substitutes, and trend.
- Processes inventory, shortage, restock, outbreak, and forecast events.
- Predicts demand and shortage risk.
- Scores substitute medicines by availability, price, distance, and side-effect similarity.
- Provides JWT-protected APIs, SDKs, webhooks, caching, dashboards, and load tests.

## Architecture

```mermaid
flowchart LR
    UI["React Operations Console"] --> GW["FastAPI Gateway"]
    SDK["External SDKs / Clients"] --> GW
    GW --> Mongo["MongoDB Operational Store"]
    GW --> Redis["Redis Cache + Streams"]
    GW --> Forecast["Forecast Engine"]
    GW --> Subs["Substitute Engine"]
    Sim["Inventory Simulator"] --> Redis
    Sim --> Mongo
    Redis --> Consumer["Event Consumer"]
    Consumer --> Webhooks["Webhook Deliveries"]
    Consumer --> Raw["Raw Event Store"]
    Mongo --> Airflow["Airflow ETL"]
    Airflow --> PG["PostgreSQL Raw/Clean/Feature Layers"]
    Prom["Prometheus"] --> Grafana["Grafana Dashboards"]
    GW --> Prom
    Consumer --> Prom
```

## Tech Stack

- Backend: FastAPI, Pydantic, async Python 3.12
- Databases: MongoDB, PostgreSQL
- Streaming and cache: Redis Streams, Redis TTL cache
- ML and data: scikit-learn, XGBoost, CatBoost, pandas, Airflow-ready SQL
- Search and intelligence: medicine registry, fuzzy matching, substitute graph
- Frontend: React, TypeScript, Leaflet, OpenStreetMap
- Observability: Prometheus, Grafana
- DevOps: Docker Compose, setup scripts, Locust

## Quick Start

Windows:

```bat
setup.bat
```

Linux/macOS:

```bash
chmod +x setup.sh
./setup.sh
```

Python-only bootstrap:

```bash
python bootstrap.py
```

The bootstrap creates `.env`, installs dependencies, starts Docker services, seeds medicines, pharmacies, and inventory, starts services, and verifies health endpoints.

Useful flags:

```bash
python bootstrap.py --pharmacies 1000 --inventory 10000
python bootstrap.py --skip-docker --skip-seed
python bootstrap.py --skip-health
```

## Service URLs

- Gateway: `http://localhost:8000`
- Pharmacy service: `http://localhost:8002`
- Inventory service: `http://localhost:8003`
- Forecast service: `http://localhost:8004`
- Substitute service: `http://localhost:8005`
- Frontend: `http://localhost:5173`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3001`
- Airflow: `http://localhost:8080`

Health endpoints:

- `GET /health`
- `GET /status`
- `GET /readiness`

## API Examples

Register and login:

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"demo@mediatlas.local","password":"DemoPassword123!","role":"Consumer"}'

curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"demo@mediatlas.local","password":"DemoPassword123!"}'
```

Resolve a typo:

```bash
curl "http://localhost:8000/api/v1/medicine/resolve?q=Dol650" \
  -H "Authorization: Bearer $TOKEN"
```

Find nearby stock:

```bash
curl "http://localhost:8000/api/v1/pharmacies/nearby?latitude=19.076&longitude=72.8777&medicine=Dolo650&radius_km=5" \
  -H "Authorization: Bearer $TOKEN"
```

Forecast demand:

```bash
curl "http://localhost:8000/api/v1/forecast?medicine=Dolo650&city=Mumbai&horizon_days=7" \
  -H "Authorization: Bearer $TOKEN"
```

Find substitutes:

```bash
curl "http://localhost:8000/api/v1/substitute?medicine=Dollo&latitude=19.076&longitude=72.8777" \
  -H "Authorization: Bearer $TOKEN"
```

## Demo Scenarios

```bash
python scripts/demo_flows.py --scenario all
```

Included scenarios:

- User searches: "I need Dolo650"
- Flu outbreak causes demand spike, stock pressure, forecast update, and webhook event
- Low-stock alert recovers through restocking
- Future external AI integration flow

## Screenshots

Add screenshots after running locally:

- `docs/screenshots/dashboard.png`
- `docs/screenshots/map-search.png`
- `docs/screenshots/grafana-overview.png`
- `docs/screenshots/load-test-report.png`

## MediFast Future Integration

MediAtlas is independent infrastructure. MediFast AI, or any other AI system, should call MediAtlas over HTTP or through the SDK.

Suggested flow:

1. External AI understands the user query using its own RAG and memory.
2. It calls `/medicine/search` or `/medicine/resolve`.
3. It calls `/pharmacies/nearby`.
4. It calls `/substitute`.
5. It calls `/forecast`.
6. It generates the final user-facing answer.

Guide: `docs/integration/medifast-guide.md`

External API guide: `docs/external-api-guide.md`

## Resume Impact

This project demonstrates:

- Microservice API design
- Event-driven architecture
- Synthetic data generation
- Geospatial querying
- Forecasting and feature engineering
- Cache design
- JWT auth and role permissions
- Webhook delivery infrastructure
- Live event subscriptions for SDK callbacks and external clients
- Monitoring and load testing
- External SDK design
- Clean integration boundaries

## Metrics

The metrics script computes resume-ready values from local MongoDB data, model evaluation output, and Locust reports:

- pharmacies seeded
- inventory records seeded
- inventory updates processed
- low-stock alerts generated
- restock recovery rate
- disease outbreaks simulated
- webhook deliveries
- forecast MAPE and RMSE
- average API latency, throughput, and error rate

Generate reports:

```bash
python scripts/generate_resume_metrics.py
```

## Folder Structure

```text
backend/
  integrations/client_sdk/       External SDK
  services/                      FastAPI services and event consumer
  shared/                        Config, DB clients, schemas, auth, cache, events
frontend/                        React + TypeScript console
ml/                              Feature generation, training, evaluation
pipelines/                       SQL warehouse layers and Airflow DAG
monitoring/                      Prometheus and Grafana config
load_tests/                      Locust scenarios and run profiles
scripts/                         Seed, demo, and metric scripts
docs/                            Architecture, integration, interview, runbooks
tests/                           Unit, API, and integration tests
```

## Deployment

Local production-shaped deployment:

```bash
docker compose up -d --build
```

AWS EC2 deployment path:

1. Provision an EC2 instance with Docker and Docker Compose.
2. Copy the repository or pull it from GitHub.
3. Configure `.env` secrets.
4. Run `docker compose up -d --build`.
5. Put the gateway behind an HTTPS reverse proxy or load balancer.
6. Export Prometheus/Grafana ports only through secure access.

## FAQ

### Is this using real pharmacy APIs?

No. MediAtlas intentionally simulates pharmacy behavior because real pharmacy APIs are not available.

### Is MediAtlas part of MediFast AI?

No. MediAtlas is independent infrastructure. MediFast AI can consume it later through APIs, SDKs, or webhooks.

### Why synthetic data?

Synthetic data makes the system runnable, demoable, and safe while still exercising real backend, data, and ML design patterns.

### Can the simulator be replaced with real integrations?

Yes. The API contracts, event stream, warehouse layers, and SDK are designed so real pharmacy or supplier feeds can replace synthetic producers.
