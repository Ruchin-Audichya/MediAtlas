# MediFast AI + MediAtlas Ecosystem Audit

Audit date: 2026-05-29
Auditor role: Principal Engineer / AI Architect / Data + Backend + ML / Product Architect
Scope: MediAtlas repository (this repo) and its contract boundary with MediFast AI (separate repo).

> This document is the Mission 1 deliverable: a full architectural audit of the
> ecosystem, current strengths, weaknesses, and the boundary between the two
> products. It reflects the state of the codebase after the integration-readiness
> pass (composed `/availability` endpoint, ranking fix, security hardening).

---

## 1. Two-system mental model

The ecosystem is intentionally split into a **brain** and a **world model**.

| | MediFast AI | MediAtlas |
|---|---|---|
| Question it answers | "What does the user mean?" | "What is happening in the pharmacy world?" |
| Nature | Conversational intelligence (LLM + RAG + memory) | Deterministic intelligence platform (APIs + events) |
| Owns | Reasoning, memory, RAG, family/conversation context, knowledge graph, safety language, final response | Inventory, pharmacy intelligence, forecasting, stock intelligence, medicine resolution, events |
| Interface | Telegram + its own pipeline | HTTP APIs, SDK, webhooks, SSE |
| Persona | Talks to humans | Talks to machines |

The two MUST stay separate: no shared database, no shared repo, no tight coupling.
All communication flows through documented contracts (APIs, SDK, events, webhooks).
This audit confirms the current code respects that boundary — MediAtlas imports
nothing from MediFast, and exposes only operational context (never conversational
text, dosing advice, or patient reasoning).

---

## 2. MediAtlas architecture (as built)

### 2.1 Service topology

```
                       ┌─────────────────────────────────────────────┐
  External AI / SDK ──►│              gateway-service (8000)          │
  (MediFast, apps)     │  auth · medicine · inventory · forecast ·    │
                       │  substitute · availability · stock-alerts ·  │
                       │  webhooks · events/stream                    │
                       └───────┬─────────────────────┬────────────────┘
                               │                     │
        ┌──────────────────────┼─────────────────────┼───────────────────┐
        ▼                      ▼                     ▼                   ▼
 pharmacy-service       inventory-service     forecast-service    substitute-service
   (8002)                 (8003)                (8004)              (8005)
        │                      │                     │                   │
        └──────────┬───────────┴───────────┬─────────┴─────────┬─────────┘
                   ▼                        ▼                   ▼
                MongoDB              Redis Streams + cache    (shared intelligence)
              (operational)                 │
                   │                         ▼
                   │                  inventory-simulator ──► events
                   │                         │
                   ▼                         ▼
              Airflow ETL             event-consumer ──► raw_events + webhook deliveries
                   │
                   ▼
              PostgreSQL (raw / clean / feature warehouse layers)

   Prometheus ◄── all services ;  Grafana ◄── Prometheus
```

### 2.2 The shared-intelligence pattern (key design decision)

All domain logic lives in `backend/shared/intelligence/` and is imported by every
service. The per-service modules (`forecast-service/app/ml/inference.py`,
`substitute-service/app/engine/...`, `inventory-service/app/simulator/catalog.py`)
are **thin re-exports** of the shared implementation. This is the single most
important structural strength: there is exactly one medicine registry, one
forecaster, one substitute engine, one enrichment builder. Logic cannot drift
between the gateway and the standalone services.

Components:
- `medicine_registry.py` — resolution, aliases, symptoms, generic↔brand, fuzzy match, ranking.
- `inventory_enrichment.py` — turns raw inventory docs into AI-ready intelligence items.
- `forecasting.py` — demand + shortage forecasting with season/weather/holiday/outbreak signals.
- `substitutes.py` — substitute scoring by availability, price, distance, side-effect similarity.
- `availability.py` — composes all of the above into one MediFast-facing response.
- `drug_knowledge.py` — **new**: reference monographs + molecule-level drug-drug interactions, loaded from a versioned, provenanced dataset (`shared/data/drug_knowledge_seed.json`).

### 2.3 Data flow

1. Seed: `seed_medicines` → `medicines`; pharmacy generator → 10k `pharmacies`; inventory generator → 100k+ `inventory`.
2. Simulation: every ~30s the simulator mutates stock, may trigger outbreaks, and publishes events to Redis Streams.
3. Consumption: `event-consumer` lands raw events in Mongo and fans out webhook deliveries (with retry + DLQ).
4. Query: gateway reads Mongo (geospatial + inventory), enriches, forecasts, and now composes.
5. Warehouse: Airflow extracts Mongo snapshots → PostgreSQL raw/clean/feature layers for ML.

### 2.4 Event flow

`StreamEvent` (versioned envelope) → Redis Stream → consumer group with per-message
ack, bounded retry, and dead-letter on repeated failure. Webhook deliveries are a
second stream with their own consumer group, HMAC signing, and exponential backoff.

---

## 3. Strengths (keep these)

- **Clean service boundaries** with a shared-intelligence core that prevents logic drift.
- **AI-ready responses**: inventory items already carry canonical name, generic, stock status, distance, price, availability confidence, forecast risk, substitutes, and trend.
- **Resilience primitives done right**: graceful cache degradation, best-effort event publish (forecast still returns if Redis is down), retry + DLQ on streams, circuit breaker + bounded retries + fallback envelope in the SDK.
- **Typed contracts end to end**: Pydantic schemas, TypedDict SDK contracts, versioned event envelope.
- **Operational maturity for a portfolio project**: Prometheus metrics, Grafana dashboards, health/readiness, Locust load tests, Airflow warehouse, one-command bootstrap.
- **Honest synthetic-data stance**: clearly documented, with contracts shaped so real feeds can replace synthetic producers.

---

## 4. Weaknesses and risks (with status)

| # | Finding | Severity | Status |
|---|---|---|---|
| 1 | MediFast had to orchestrate 4 sequential calls (resolve → inventory → substitute → forecast) to build the target experience — 4 timeouts, 4 failure modes, more latency | High | **Fixed**: added composed `/availability` endpoint with independent section degradation |
| 2 | Symptom search tie-break was reverse-alphabetical, so a topical gel ("Volini Gel") could outrank Combiflam/Dolo650 for "body ache" | Medium | **Fixed**: curated priority decay + demand-weight tiebreaker |
| 3 | Test suite could not run: two services both define top-level `app` package; pytest import collision | High | **Fixed**: `tests/conftest.py` `load_service_module` purges cached `app` before switching service root |
| 4 | `JWT_SECRET_KEY` had a working weak default — a silently-insecure production deploy was possible | High | **Fixed**: `validate_runtime_secrets()` fails fast in production-like envs; gateway calls it on startup |
| 5 | Rate limiting keyed on client IP only — many tenants behind one proxy/NAT share a bucket | Medium | **Fixed**: key on JWT subject when present, fall back to IP |
| 6 | No medicine–medicine interaction / contraindication data; substitutes are availability-driven, not clinical-safety-driven | Medium | Open — see roadmap; this stays MediFast's safety responsibility for now |
| 7 | Forecasting is heuristic (season/weather/holiday/outbreak multipliers), not the trained model in `ml/training` | Medium | Open — model exists but inference path uses heuristic; acceptable for demo, flagged for production |
| 8 | `medicines` collection is seeded but most reads use the in-process catalog; two sources of medicine truth | Low | Open — registry is authoritative; Mongo copy is for warehouse/analytics only (documented) |
| 9 | No automated contract test asserting the SDK matches live gateway responses | Low | Open — add SDK↔gateway round-trip test once Mongo is in CI |
| 10 | Single Redis used for cache + streams; no separation of failure domains | Low | Open — roadmap (separate cache vs. bus) |

---

## 5. API surface (current)

All under `/api/v1`, JWT-protected unless noted.

| Endpoint | Purpose | MediFast use |
|---|---|---|
| `POST /auth/register`, `/auth/login`, `/auth/refresh` | Auth | Service account login |
| `GET /medicine/resolve?q=` | Canonical resolution + confidence | Normalize free text |
| `GET /medicine/search?q=` | Ranked matches (symptom/alias/generic) | Discovery |
| `GET /drug/info?q=` | Reference monograph: uses, side effects, contraindications, warnings, interacts-with | Drug understanding |
| `GET /drug/interactions?medicines=a,b,c` | Pairwise drug-drug interaction report (molecule-level, severity-graded) | Combination safety triage |
| `GET /pharmacies/nearby` | Geospatial pharmacy + optional stock | Map / distance |
| `GET /inventory` | Rich inventory intelligence (paginated) | Detailed stock |
| `GET /forecast` | Demand + shortage forecast | Shortage context |
| `GET /substitute` | Scored substitutes | Alternatives |
| **`GET /availability?q=`** | **Composed: resolve + inventory + substitutes + forecast + summary** | **Primary one-call entry point** |
| `GET /stock-alerts` | Low-stock alerts (Admin/Pharmacy) | Ops |
| `POST /webhooks/register` | Durable event delivery (Admin) | Async updates |
| `GET /events/stream` | Live SSE | Live updates |
| `GET /health`, `/status`, `/readiness`, `/metrics` | Ops (no auth) | Monitoring |

---

## 6. Duplication analysis (Mission 4)

Verdict: **low duplication, strong boundaries.** The audit specifically checked for
the two duplication risks called out in the brief:

1. **Cross-product duplication (MediFast ↔ MediAtlas).** None. MediAtlas owns
   inventory/pharmacy/forecast/stock intelligence and resolution-for-availability.
   It does not implement memory, RAG, family context, or conversational reasoning.
   The composed `/availability` response deliberately stops at operational context.

2. **In-repo duplication.** The per-service `ml/inference.py`, substitute engine,
   and simulator catalog are re-exports of the shared modules, not copies. The one
   remaining soft-duplication is medicine truth existing both in-process
   (`MEDICINE_CATALOG`) and in the `medicines` Mongo collection; the in-process
   registry is authoritative and the Mongo copy is analytics-only. Documented, not
   a logic risk.

Boundary recommendation going forward: any new "what does the user mean" logic
belongs in MediFast; any new "what is the pharmacy world doing" logic belongs in
MediAtlas. The `/availability` summary is the contract seam — it gives MediFast
machine-readable signals (`available_nearby`, `recommend_substitutes`,
`shortage_risk`) without making MediFast re-derive them, and without MediAtlas
generating user-facing prose.

---

## 7. Production-readiness snapshot

| Dimension | State | Notes |
|---|---|---|
| Auth | Good | JWT, roles, refresh, startup secret guard |
| Rate limiting | Good | Per-subject + IP fallback |
| Caching | Good | TTL per resource, degrades gracefully |
| Observability | Good | Prometheus + Grafana + structured errors + request IDs |
| Validation | Good | Pydantic everywhere, query bounds |
| Resilience | Good | Retry/DLQ, circuit breaker, best-effort publish, section-level degradation |
| Testing | Improved | 27 unit/contract tests pass locally; needs Mongo-backed integration tests in CI |
| Security depth | Moderate | No secret manager, no mTLS between services, single Redis failure domain |
| ML rigor | Moderate | Heuristic forecast in serving path; trained model not yet wired to inference |

Scores: **Production readiness 7/10**, **Integration readiness 9/10** (post-`/availability`).

---

## 8. What changed in this pass

See the "Files modified" section of the work summary. Headline changes:
- New composed `/availability` endpoint + `AvailabilityIntelligenceService` (no duplication; reuses existing components).
- Medicine ranking fix (clinical priority + demand-weight tiebreaker).
- Test suite repaired (service `app` package isolation) + new tests (availability, config security).
- Security hardening (JWT secret startup guard, per-subject rate limiting).
- SDK `get_availability()` one-call method.
- Docs: this audit, the MediFast integration guide, the dataset strategy, and the startup roadmap.
