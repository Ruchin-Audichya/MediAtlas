# MediAtlas

**A pharmacy world-model platform.** Synthetic 10,000-pharmacy network with live inventory streams, demand and shortage forecasting, substitute scoring, drug knowledge (side effects, contraindications, drug-drug interactions), and a one-call AI-context API consumed by external AI apps over **HTTP** and **MCP**.

MediAtlas is the data plane. It is intentionally **not** a chatbot, an LLM, or a reasoning engine. It answers one question for any AI app that asks: *"what is happening in the pharmacy world right now?"* Your AI app keeps the orchestration, RAG, memory, safety language, and final wording.

```
                    ┌────────────────────────────────────────┐
                    │    Reasoning Layer (your AI app)        │
                    │    RAG · Memory · Knowledge Graph       │
                    │    Family Context · Conversation        │
                    └─────────────────┬──────────────────────┘
                                      │ one tool call
                                      ▼
                    ┌────────────────────────────────────────┐
                    │           MediAtlas                     │
                    │   Pharmacy World Model                  │
                    │   Inventory · Forecast · Drug Knowledge │
                    │   Substitutes · Pharmacy Network        │
                    │   Disease Signals · Event Streams       │
                    └─────────────────┬──────────────────────┘
                                      │ AI Context Packet
                                      ▼
                  { medicine, generic, availability,
                    stock_status, nearby_pharmacies,
                    substitutes, forecast, shortage_risk,
                    interactions, confidence, facts[] }
                                      │
                                      ▼
                    ┌────────────────────────────────────────┐
                    │   Synthesis + Safety Layer (your app)   │
                    │   Evidence merge · Memory injection     │
                    │   Safety validation · Final formatting  │
                    └─────────────────┬──────────────────────┘
                                      ▼
                                Final Response
```

---

## Table of contents

- [Why it exists](#why-it-exists)
- [The story (STAR)](#the-story-star)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [Service URLs and ports](#service-urls-and-ports)
- [The platform's primary call: `/ai/context`](#the-platforms-primary-call-aicontext)
- [API surface](#api-surface)
- [SDK / Engine](#sdk--engine)
- [MCP server](#mcp-server)
- [Multi-tenancy: tenants, API keys, quotas](#multi-tenancy-tenants-api-keys-quotas)
- [Drug knowledge layer](#drug-knowledge-layer)
- [Forecasting and disease signals](#forecasting-and-disease-signals)
- [Event-driven backbone](#event-driven-backbone)
- [Observability](#observability)
- [Configuration reference](#configuration-reference)
- [Repository layout](#repository-layout)
- [Testing](#testing)
- [Roadmap](#roadmap)
- [Documentation index](#documentation-index)
- [Boundary, ethics, and disclaimers](#boundary-ethics-and-disclaimers)
- [License](#license)

---

## Why it exists

Real pharmacy APIs are not generally available to independent developers, and the operational questions that an AI healthcare app actually has — *is this medicine in stock near the user, when is it likely to run out, what can replace it, what does it interact with?* — sit outside what a generic LLM can answer reliably.

MediAtlas is the missing infrastructure layer:

- A realistic, production-shaped pharmacy network (10,000 pharmacies, 100,000+ inventory records).
- A live inventory simulation that produces stock changes, restocks, demand spikes, low-stock alerts, and disease outbreaks as **events**.
- An intelligence layer that does normalization, forecasting, substitute scoring, and drug-knowledge lookup deterministically.
- A single sophisticated **AI Context Packet** that any AI app can fetch with one HTTP call.
- A clean boundary that keeps reasoning, memory, safety, and prose out — those stay in the calling app.

Because all the contracts (events, REST, SDK, MCP, OpenAPI) are stable, the synthetic producers can later be replaced by real feeds without breaking anything downstream.

---

## The story (STAR)

> *Situation* — Independent AI healthcare projects can't reach real pharmacy data, but they need it to answer practical questions ("Dolo near me", "is this combination safe", "is this likely to run out tomorrow"). Building all of that inside the AI app couples reasoning to inventory and creates an un-reusable monolith.
>
> *Task* — Stand up a separate, infrastructure-grade pharmacy world model. It must be runnable end-to-end on a laptop, expose stable contracts any AI app can consume, and never bake in reasoning or LLM behaviour. The boundary needs to be the kind a senior engineer would defend in a design review.
>
> *Action* — Built MediAtlas as a microservice platform: shared-intelligence core (medicine resolution, inventory enrichment, forecasting, substitutes, drug knowledge) reused by every service to prevent logic drift. Event-driven simulation on Redis Streams with consumer groups, retries, DLQ, webhooks, and SSE. A composed `/ai/context` endpoint that resolves a query and concurrently gathers availability, drug knowledge, and interactions with **section-level graceful degradation**. A high-level `MediAtlasEngine` SDK with API-key auto-connect, token refresh, circuit breaker, retries, and bounded fallback envelopes. An MCP server that exposes the same engine to LLM tools (Claude Desktop, Cursor) over JSON-RPC. Multi-tenancy with hashed API keys, per-tenant rate-limit precedence, per-tenant Prometheus metrics, and an idempotent provisioning script. Production hardening: JWT secret startup guard, per-subject rate limiting, structured error envelopes, request-context middleware, observability, and load tests.
>
> *Result* — One repo, one command (`python -m mediatlas up`), and any AI app can connect with two env vars and get a single sophisticated packet back. **66 tests** pass locally; full Python compile is clean. The boundary is enforced in code (the data plane has no LLM, no RAG, no memory), documented in `docs/`, and demonstrated by the SDK that any consumer can drop in.

---

## Architecture

### Service topology

```
                            ┌───────────────────────────┐
   AI clients / SDK ───────►│  gateway-service (8000)    │
   MCP clients     ───────►│   /ai/context               │
                           │   /availability /forecast   │
                           │   /substitute /drug/*       │
                           │   /tenants /webhooks /events│
                           └────┬────────────┬──────┬───┘
                                │            │      │
   ┌──────────────────┬─────────┼────────────┼──────┼───────────┐
   ▼                  ▼         ▼            ▼      ▼           ▼
 pharmacy-svc   inventory-svc   forecast-svc   substitute-svc   event-consumer
   (8002)         (8003)          (8004)         (8005)
        │              │             │              │              │
        ▼              ▼             ▼              ▼              ▼
                   MongoDB              Redis Streams + cache    raw_events
                     │                       │                   webhook_deliveries
                     │                       ▼
                     │                inventory-simulator → events
                     ▼
                Airflow ETL → PostgreSQL warehouse (raw / clean / feature)

   Prometheus ◄─── all services ;  Grafana ◄─── Prometheus
```

### The shared-intelligence pattern (the key design decision)

All domain logic lives in `backend/shared/intelligence/`. Each microservice **re-exports** from that core rather than re-implementing it:

| Module | Responsibility |
|---|---|
| `medicine_registry.py` | Resolution (typo-tolerant, symptom-aware), aliases, generic↔brand, fuzzy scoring with curated clinical priority |
| `inventory_enrichment.py` | Turns raw inventory rows into AI-ready intelligence items (canonical name, generic, stock status, distance, price, availability confidence, forecast risk, trend) |
| `forecasting.py` | Demand and shortage forecasting combining seasonality, weather, holiday, outbreak severity, and stock pressure |
| `substitutes.py` | Substitute scoring (availability + price + distance + side-effect similarity) |
| `drug_knowledge.py` | Reference monographs and molecule-level drug-drug interactions, loaded from a versioned, provenanced dataset |
| `availability.py` | Composes `/availability` from the above with concurrent gathering and per-section degradation |
| `ai_context.py` | Composes `/ai/context` (resolution + availability + drug + interactions + flat `facts[]` array) |

This is what keeps the gateway and standalone services consistent. A bug or improvement is fixed once.

---

## Tech stack

| Layer | Tools |
|---|---|
| API services | FastAPI · Pydantic v2 · async Python 3.12 |
| Data stores | MongoDB · PostgreSQL · Redis · ChromaDB |
| Streaming | Redis Streams + consumer groups + DLQ + webhooks (HMAC-signed) + SSE |
| ML / data | scikit-learn · XGBoost · CatBoost · pandas · Airflow-ready SQL |
| Frontend | React · TypeScript · Leaflet · Vite |
| Observability | Prometheus · Grafana · Locust |
| DevOps | Docker Compose · one-command bootstrap · `python -m mediatlas` CLI |

---

## Quick start

### One command (works on macOS, Linux, and Windows)

```bash
python -m mediatlas up
```

That single command will:

1. Create `.env` from `.env.example` if missing.
2. Install Python deps in editable mode.
3. Bring up Mongo, Postgres, Redis, ChromaDB.
4. Seed medicines, ingest the drug-knowledge dataset, generate 10k pharmacies and 100k+ inventory records.
5. Start every backend service, the inventory simulator, the event consumer, Prometheus, and Grafana.
6. Wait for health checks, then **provision a default tenant + API key** and print a copy-paste env block any AI app can drop into its environment.

You can scope the run:

```bash
python -m mediatlas up --pharmacies 1000 --inventory 10000
python -m mediatlas up --skip-docker --skip-seed --skip-health
python -m mediatlas connect          # mint/refresh a tenant key only
python -m mediatlas status           # health-check the running platform
python -m mediatlas mcp              # run the MCP server on stdio
```

### Prerequisites

- Python 3.12
- Docker Desktop (or any Docker Compose-compatible runtime)

If `python -m mediatlas up` is your first command in a fresh clone, the helper `./setup.sh` (macOS / Linux) creates a `.venv`, installs the project in editable mode, then invokes the same `python -m mediatlas up` for you. Windows users can do the equivalent in two lines: `python -m venv .venv && .venv\Scripts\activate && pip install -e ".[dev]" && python -m mediatlas up`.

### Useful Make targets

```bash
make start          # python -m mediatlas up
make connect        # python -m mediatlas connect
make status         # python -m mediatlas status
make mcp            # python -m mediatlas mcp
make test           # pytest
make seed-medicines
make ingest-drug-knowledge
make validate-intelligence
```

---

## Service URLs and ports

| Service | URL |
|---|---|
| API gateway | `http://localhost:8000` |
| Pharmacy service | `http://localhost:8002` |
| Inventory service | `http://localhost:8003` |
| Forecast service | `http://localhost:8004` |
| Substitute service | `http://localhost:8005` |
| Frontend (operations console) | `http://localhost:5173` |
| Prometheus | `http://localhost:9090` |
| Grafana | `http://localhost:3001` (admin / mediatlas) |
| Airflow | `http://localhost:8080` |

Health endpoints are uniform across every service: `GET /health`, `GET /status`, `GET /readiness`, `GET /metrics`.

---

## The platform's primary call: `/ai/context`

`GET /api/v1/ai/context` is the single endpoint most AI consumers should use. It resolves a free-text medicine, then concurrently fetches availability, drug knowledge, and interactions, and returns one sophisticated packet:

```bash
curl -G "http://localhost:8000/api/v1/ai/context" \
  -H "Authorization: Bearer $MEDIATLAS_API_KEY" \
  --data-urlencode "q=Dolo" \
  --data-urlencode "latitude=19.0760" \
  --data-urlencode "longitude=72.8777" \
  --data-urlencode "city=Mumbai" \
  --data-urlencode "also_taking=Ecosprin 75,Combiflam"
```

```jsonc
{
  "medicine": { "resolved_name": "Dolo650", "generic": "Paracetamol", "category": "fever", "confidence": 1.0 },
  "summary":  { "available_nearby": true, "best_pharmacy_name": "Sharma Pharmacy",
                "nearest_distance_km": 1.2, "max_stock_nearby": 22,
                "shortage_risk": 0.42, "recommend_substitutes": false },
  "availability": { "summary": { /* ... */ }, "inventory": { /* ranked items */ },
                    "substitutes": { /* scored */ }, "forecast": { /* points */ } },
  "drug": { "uses": [...], "side_effects": [...], "contraindications": [...], "warnings": [...] },
  "interactions": { "interaction_count": 1, "highest_severity": "moderate",
                    "interactions": [ /* most severe first */ ] },
  "facts": [
    "Identified medicine: Dolo650 (generic: Paracetamol).",
    "Available nearby at Sharma Pharmacy (1.2 km away) with up to 22 units in stock.",
    "Forecast shortage risk is moderate (0.42).",
    "Notable side effects: nausea (uncommon), rash (rare).",
    "Interaction alert: Combiflam + Ecosprin 75 is graded moderate. Avoid routine combination; separate dosing and seek guidance.",
    "This is reference and operational data only. Apply the application's own safety policy before responding to the user."
  ],
  "meta": { "partial": false, "sections_included": ["availability","drug","interactions"],
            "sections_degraded": [], "elapsed_ms": 17.5, "schema_version": 1 },
  "disclaimer": "Reference and operational data only. Not medical advice. ..."
}
```

**Key properties of the packet**

- **One round trip** instead of four (resolve → inventory → substitutes → forecast).
- **Section-level graceful degradation**: a slow forecast doesn't block the rest. Failed sections are marked `degraded` (consumers must treat that as "ignore", *never* "no stock").
- **`facts[]`** is an ordered, prompt-ready statement list — drop straight into an LLM prompt.
- **`summary`** is a machine-readable verdict so consumers don't re-derive it.
- **Disclaimer** present on every drug-data response. The platform serves reference facts; the consuming app owns patient-specific safety reasoning.

---

## API surface

All under `/api/v1`. JWT auth or API key in `Authorization: Bearer <token>`.

### Composed (recommended for AI apps)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/ai/context` | Composed resolution + availability + drug + interactions + `facts[]` |
| `GET` | `/availability` | Composed resolution + inventory + substitutes + forecast |

### Granular

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/medicine/resolve?q=` | Canonical typo-tolerant resolution |
| `GET` | `/medicine/search?q=` | Ranked matches (alias / symptom / generic / category) |
| `GET` | `/inventory` | Rich inventory intelligence (paginated, geo-aware) |
| `GET` | `/pharmacies/nearby` | Geospatial pharmacy + optional stock |
| `GET` | `/forecast` | Demand + shortage forecast for `(medicine, city)` |
| `GET` | `/substitute` | Scored substitutes |
| `GET` | `/drug/info?q=` | Reference monograph (uses, side effects, contraindications, warnings, interacts-with) |
| `GET` | `/drug/interactions?medicines=a,b,c` | Pairwise drug-drug interactions, graded `minor` / `moderate` / `major` |
| `GET` | `/stock-alerts` | Recent low-stock alerts (Admin / Pharmacy) |

### Identity, lifecycle, events

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/auth/register` · `/auth/login` · `/auth/refresh` | User JWT |
| `GET` | `/auth/whoami` | Echo the principal bound to the presented credential |
| `POST` | `/tenants` (Admin) | Create a tenant |
| `POST` | `/tenants/{id}/keys` (Admin) | Mint an API key (plaintext returned exactly once) |
| `GET` | `/tenants/{id}/keys` (Admin) | List a tenant's keys (no plaintext) |
| `DELETE` | `/tenants/{id}/keys/{key_id}` (Admin) | Revoke a key |
| `POST` | `/webhooks/register` (Admin) | Durable webhook subscriptions |
| `GET` | `/events/stream?types=...` | Live SSE event subscription |
| `GET` | `/health` · `/status` · `/readiness` · `/metrics` | Ops (no auth) |

OpenAPI 3.1 lives at `GET /openapi.json` and is the canonical contract.

---

## SDK / Engine

The Python SDK ships in `backend/integrations/client_sdk/` and has two layers.

**`MediAtlasClient`** is the transport-level SDK: explicit login, every endpoint as a method, circuit breaker, exponential backoff, bounded retries, and a graceful fallback envelope on transport failure.

**`MediAtlasEngine`** is the high-level zero-ceremony layer most consumers should use:

```python
import os
os.environ["MEDIATLAS_BASE_URL"] = "http://localhost:8000"
os.environ["MEDIATLAS_API_KEY"]  = "ma_…"   # printed once by the bootstrap

from integrations.client_sdk import MediAtlasEngine

engine = MediAtlasEngine.from_env()
packet = engine.context(
    q="Dolo",
    latitude=19.0760, longitude=72.8777, city="Mumbai",
    also_taking=["Ecosprin 75", "Combiflam"],
)
```

Engine behaviour:

- Reads `MEDIATLAS_API_KEY` first; if absent, falls back to a service-account login.
- API keys skip the login dance entirely and have no refresh path (long-lived; rotation is explicit).
- Returns the SDK's `UnavailableResponse` envelope on full transport failure rather than raising — the consumer can detect `status == "unavailable"` and degrade gracefully.

Direct subcalls are still available via `engine.client.get_drug_info(...)`, `check_interactions(...)`, `get_availability(...)`, `get_forecast(...)`, etc.

---

## MCP server

For LLM tooling that supports the Model Context Protocol (Claude Desktop, Cursor, future MCP agents), MediAtlas ships a stdio JSON-RPC adapter that exposes the same engine — **no logic duplication, just a different transport**.

```bash
python -m mediatlas mcp
```

Tools published over MCP:

- `mediatlas_ai_context` (the recommended single tool)
- `mediatlas_resolve_medicine`
- `mediatlas_availability`
- `mediatlas_drug_info`
- `mediatlas_check_interactions`

Claude Desktop config:

```json
{
  "mcpServers": {
    "mediatlas": {
      "command": "python",
      "args": ["-m", "mediatlas", "mcp"],
      "env": {
        "MEDIATLAS_BASE_URL": "http://localhost:8000",
        "MEDIATLAS_API_KEY": "ma_…"
      }
    }
  }
}
```

When to use which:

- **Backend services / mobile / web apps** → HTTP API + Engine SDK.
- **MCP-aware LLM clients** → MCP server.

Both surfaces, one engine, one set of disclaimers. See `docs/mcp-vs-api.md`.

---

## Multi-tenancy: tenants, API keys, quotas

MediAtlas is a true multi-tenant platform.

- A **tenant** has a stable id, a contact email, a plan, and an optional rate-limit override.
- An **API key** is a long-lived bearer credential bound to a tenant. Only `sha256(plaintext_key)` plus a non-secret 11-char prefix are persisted. Plaintext is shown **exactly once** at mint time.
- The `Authorization: Bearer <token>` header accepts JWT, env-CSV bootstrap key, or DB-backed API key — the auth layer tries them cheapest-first.
- **Rate-limit precedence**: tenant id (when API-key authed) → JWT subject → client IP. Two keys in one tenant share one budget. One tenant cannot starve others behind a shared NAT.
- **Per-tenant Prometheus counter**: `mediatlas_tenant_requests_total{tenant_id, auth_type, outcome}`.
- **Idempotent provisioning**: `scripts/provision_tenant.py` (also wired into `python -m mediatlas up`) creates a default tenant on first boot, mints one key, prints the env block, and is a safe no-op on reruns.

Full docs: `docs/multi-tenancy.md`.

---

## Drug knowledge layer

All drug facts live in a versioned, provenanced dataset (`backend/shared/data/drug_knowledge_seed.json`), not in code.

- **Ingredient-level monographs** with uses, side effects (with frequency), contraindications, warnings, dosage forms, and Rx status.
- **Combination decomposition** so multi-ingredient products (Combiflam, Pantocid DSR, Augmentin 625…) automatically inherit the union of their components' facts.
- **Drug-drug interactions** at the molecule level with `minor` / `moderate` / `major` severity, mechanism, and recommendation.
- **Validation and ingestion**: `python scripts/ingest_drug_knowledge.py` validates the dataset (schema, severity enums, no orphan interactions, every catalog ingredient covered) and `--write` upserts into MongoDB with provenance (`source`, `source_rank`, `last_updated`).

The bundled seed is textbook-level pharmacology — useful out of the box. For production clinical use, ingest an authoritative licensed source (RxNorm, openFDA, DrugBank, national formulary) at a higher `source_rank`. The contract surface does not change.

Full plan: `docs/drug-knowledge-plan.md`. Dataset strategy and validation layers: `docs/dataset-strategy.md`.

---

## Forecasting and disease signals

Demand and shortage forecasting is part of the data plane:

- Combines historical demand from local inventory, seasonality, weather scoring, holiday flags, stock pressure, and active disease-outbreak severity.
- Returns `expected_demand` with bounds and an explicit `shortage_risk ∈ [0,1]` for each day.
- `disease_outbreaks` is a first-class signal (not a forecasting sub-feature). The simulator opens outbreaks in real cities, marks affected medicines, and drives the forecaster's `outbreak_signal`.

Forecasting is **explainable**: the trend is a deterministic combination of named factors so a consumer can quote the why ("rising demand because monsoon weather + fever outbreak in Mumbai").

---

## Event-driven backbone

Every meaningful change in the world becomes an event:

| Event type | When |
|---|---|
| `StockUpdated` | Simulator updates a row's stock |
| `LowStockAlert` | Stock crossed the threshold |
| `RestockCreated` / `RestockCompleted` | Restocking lifecycle |
| `DemandSpikeDetected` | Sudden demand pressure |
| `DiseaseOutbreak` | Outbreak engine starts a window |
| `ForecastUpdated` | Forecast was recomputed |
| `PharmacyOpened` / `PharmacyClosed` | Network changes |

Events flow through Redis Streams with consumer groups, retry-with-backoff, and a dead-letter stream for poison messages. Two delivery channels are available to consumers:

- **Webhooks** (`POST /webhooks/register`) — durable, retried with exponential backoff, HMAC-signed with your shared secret. At-least-once delivery; deduplicate using `X-MediAtlas-Delivery`.
- **Server-Sent Events** (`GET /events/stream`) — live in-session updates, with `event:` framing and periodic heartbeats.

Use **webhooks** for things that must survive your process restarts. Use **SSE** for things tied to an active session.

---

## Observability

| Signal | Source |
|---|---|
| `mediatlas_http_requests_total{service, method, path, status}` | Every request |
| `mediatlas_http_request_latency_seconds{service, method, path}` | Histogram |
| `mediatlas_tenant_requests_total{tenant_id, auth_type, outcome}` | Per-tenant traffic |
| `mediatlas_cache_events_total{service, cache_name, result}` | Hit / miss / unavailable / write_failed |
| `mediatlas_stream_events_total{service, event_type, status}` | Event throughput |
| `mediatlas_inventory_updates_total{city, medicine, update_type}` | Simulator activity |
| `mediatlas_failed_events_total{service, event_type}` | DLQ + webhook failures |
| `mediatlas_forecast_mape` | Forecast accuracy histogram |
| `mediatlas_active_user_requests_total{role}` | Authenticated traffic by role |

Every response carries `X-Request-ID`, `X-Service-Name`, `X-Response-Time-ms`, and (when applicable) `X-Key-Fingerprint`. Errors are returned in a consistent service-shaped envelope. Grafana dashboards are pre-provisioned; load tests are in `load_tests/` (Locust).

---

## Configuration reference

All settings have safe local defaults; override via `.env`.

| Variable | Purpose |
|---|---|
| `APP_ENV` | `local` (default) / `dev` / `staging` / `production`. Production-like envs trigger the JWT-secret strength guard. |
| `MONGO_URI`, `MONGO_DB` | Operational store. |
| `POSTGRES_DSN` | Warehouse layers. |
| `REDIS_URL`, `REDIS_STREAM_INVENTORY`, `REDIS_STREAM_DLQ`, `REDIS_STREAM_WEBHOOKS` | Cache and event bus. |
| `CHROMA_HOST`, `CHROMA_PORT` | Semantic index. |
| `API_RATE_LIMIT` | slowapi syntax (e.g. `120/minute`). |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_MINUTES`, `REFRESH_TOKEN_DAYS` | Auth. **Production-like envs reject weak/default secrets at startup**. |
| `MEDIATLAS_SERVICE_KEYS` | Optional CSV of `name:sha256_hex:role` for bootstrap service keys (DR fallback). |
| `MEDIATLAS_BASE_URL`, `MEDIATLAS_API_KEY` | Read by the SDK / Engine. |
| `MEDIATLAS_SERVICE_EMAIL`, `MEDIATLAS_SERVICE_PASSWORD` | Legacy username/password fallback for the engine. |
| `PHARMACY_SEED`, `INVENTORY_SEED` | Reproducible synthetic data. |

---

## Repository layout

```
backend/
  integrations/
    client_sdk/                 # transport SDK + high-level Engine + MCP-friendly tools
    mcp_server/                 # stdio JSON-RPC MCP adapter (no extra deps)
  services/
    gateway-service/            # public API facade
    pharmacy-service/           # pharmacy profiles + 10k generator
    inventory-service/          # inventory APIs + 30s simulator
    forecast-service/           # forecast API
    substitute-service/         # substitute API
    event-consumer/             # Redis Streams + webhook delivery workers
  shared/
    cache/                      # Redis TTL cache
    core/                       # config, errors, health
    data/                       # versioned datasets (drug knowledge seed)
    db/                         # Mongo + Postgres + Chroma clients
    events/                     # stream producers / consumers / schemas
    intelligence/               # the brains: registry, enrichment, forecast,
                                # substitutes, drug knowledge, availability,
                                # ai_context — re-exported by every service
    models/                     # domain enums and dataclasses
    observability/              # Prometheus metrics + middleware
    repositories/               # data access (inventory, pharmacy, user, tenant)
    schemas/                    # all public Pydantic contracts
    security/                   # auth, rate limiting, service keys
    utils/                      # geo, etc.
    webhooks/                   # registration + delivery + signing
mediatlas/                      # `python -m mediatlas` CLI (up / connect / status / mcp)
frontend/                       # React + TypeScript operations console
ml/                             # feature engineering + training scaffolding
pipelines/                      # Airflow DAG + warehouse SQL (raw / clean / feature)
monitoring/                     # Prometheus rules + Grafana dashboards
load_tests/                     # Locust scenarios + run profiles
scripts/                        # seed / ingest / validate / provision / demo
docs/                           # architecture, integration, runbooks, plans
tests/                          # unit + api + integration tests
docker/                         # Dockerfile.backend
```

---

## Testing

```bash
make test
```

The suite covers:

- Medicine resolution, ranking, semantic and symptom search
- Inventory generator and pharmacy generator
- Inventory enrichment (AI-ready response shape)
- Substitute scoring weights and bounds
- Availability composer (resolution gating, ranking, per-section degradation, summary promotion)
- AI context assembler (facts ordering, interaction-risk promotion, fallbacks)
- Drug knowledge (brand/typo/combination/ingredient resolution, interactions, severity ordering)
- Tenant repository (mint / fingerprint / revoke / per-tenant isolation, no plaintext leakage)
- Rate-limit key precedence (tenant > JWT subject > IP)
- Config security (JWT secret strength guard)
- MCP server (initialize, tools/list, tools/call, error paths)
- Gateway contract (every advertised route is registered)
- Event schema round-trip

A test isolation helper (`tests/conftest.py:load_service_module`) safely loads the per-service `app` package even though every microservice defines its own top-level `app`. This is the kind of subtle problem that's worth knowing exists.

Compile check:

```bash
python -m compileall -q backend tests scripts mediatlas bootstrap.py
```

---

## Roadmap

Already shipped:

- Composed `/availability` and `/ai/context`
- Drug knowledge (monographs + interactions, combination decomposition)
- Multi-tenancy (tenants, hashed API keys, per-tenant rate limit, per-tenant metrics, idempotent provisioning)
- MCP adapter
- High-level Engine SDK with API-key auto-connect
- Section-level graceful degradation
- Production hardening (secret guard, structured errors, request context, observability)
- Event backbone (Redis Streams, retries, DLQ, webhooks, SSE)

Next:

- Wire `rate_limit_override` per tenant into slowapi at request time
- Per-tenant audit log (capped collection)
- Tenant-scoped webhook subscriptions
- Replace heuristic forecast with the trained model in the serving path
- Ingest an authoritative real drug-knowledge dataset at higher `source_rank`
- CI pipeline (lint + tests + compile + Mongo-backed integration test)

Future:

- Plans + billing metering
- mTLS or signed internal tokens between services
- Secret manager + automated rotation
- API deprecation policy + `/v2`

---

## Documentation index

- `docs/ecosystem-audit.md` — full architectural audit
- `docs/medifast-integration-guide.md` — primary integration contract for AI consumers
- `docs/medifast-sprint-1.md` — exact v1 contract reference (auth headers, error codes, alias paths, webhook signing)
- `docs/external-api-guide.md` — REST guide for any external consumer
- `docs/api/endpoints.md` — endpoint reference
- `docs/multi-tenancy.md` — tenants, API keys, rate-limit precedence
- `docs/drug-knowledge-plan.md` — drug knowledge data model and lifecycle
- `docs/dataset-strategy.md` — ingestion, validation, dedupe, quality scoring
- `docs/mcp-vs-api.md` — when to use MCP, when to use HTTP
- `docs/architecture/system-design.md` — system design summary
- `docs/architecture/code-audit.md` — historical audit log
- `docs/runbooks/local-dev.md` — local dev runbook
- `docs/integration/{python,nodejs,typescript,fastapi,express,curl,webhooks}.md` — language-specific integration recipes
- `docs/load-testing.md` — Locust profiles
- `docs/demo-flows.md` — demo scenarios
- `docs/startup-readiness-roadmap.md` — what would fail at scale and how it's fixed

---

## Boundary, ethics, and disclaimers

- **MediAtlas is reference and operational data.** It is not medical advice. Every drug-data response carries an explicit disclaimer.
- **The consuming app owns reasoning, memory, safety language, and the final user-facing response.** This boundary is enforced in code: the data plane has no LLM, no RAG, no orchestration loop.
- **Synthetic but production-shaped data.** The pharmacy network and inventory streams are synthetic by design (real pharmacy APIs aren't generally available). Contracts are stable so real feeds can replace synthetic producers without breaking consumers.
- **Drug knowledge seed is textbook-level pharmacology.** For production clinical use, ingest an authoritative licensed source via the dataset strategy.
- **No PHI on this side.** MediAtlas stores operational and pharmaceutical attribute data, never patient data. PHI stays in the consuming app.

---

## License

TBD. The repository is currently published as a portfolio / reference implementation; choose and add a license before any redistribution.
