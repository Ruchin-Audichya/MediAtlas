# MediAtlas Startup-Readiness Roadmap

Mission 8 deliverable. If MediAtlas were the foundation of a startup-scale
healthcare intelligence platform, here is what is missing, what would fail at
scale / under load / under real users, and the phased plan to get there.

---

## 1. What is missing today

| Area | Gap | Impact |
|---|---|---|
| Real data | Curated synthetic catalog; no real drug/inventory feeds | Cannot serve real availability |
| ML serving | Forecast uses heuristics, not the trained model | Forecast accuracy unproven |
| Secrets | Env-var secret + startup guard; no secret manager | Rotation/management manual |
| Multi-tenancy | Roles exist; no tenant isolation, quotas, or billing | Cannot onboard partners safely |
| Service-to-service auth | Internal services trust the network | Lateral movement risk |
| Data durability | Single Mongo/Redis, no documented backup/restore | Data loss risk |
| CI/CD | Tests run locally; no pipeline in repo | Regressions can ship |
| API versioning policy | `/v1` exists; no deprecation policy | Breaking changes risky |
| SLOs / alerting | Metrics + dashboards exist; no SLOs or alert rules | No error budget discipline |

---

## 2. What would fail at scale

- **Single Redis for cache + stream + webhook bus.** One failure domain; under load, stream backpressure can evict cache and vice versa. → Split into separate Redis (or Redis for cache, a managed bus for events).
- **Mongo `count_documents` on every paginated query.** Exact counts get expensive on large collections. → Use estimated counts or cursor-based pagination.
- **`/availability` fan-out per request.** Each call does a geo query + inventory scan + substitute scan + forecast aggregation. → Pre-aggregate hot medicines per city; cache aggressively (already 90s TTL); add read replicas.
- **Forecast Mongo aggregation with `$lookup` per request.** Joins inventory↔pharmacy at query time. → Precompute city-medicine demand signals in the feature warehouse.
- **Geospatial `$geoNear` with `limit 1000` for radius fan-out.** Large radii in dense cities scan many docs. → Tile/grid pre-bucketing, or cap + paginate.

## 3. What would fail under load

- No connection pooling limits documented for Mongo/Redis under burst.
- Rate limiting is per-instance (slowapi in-memory); behind N replicas the effective limit is N× intended. → Move to a shared store (Redis-backed limiter).
- SSE streams hold a connection + a Redis read per subscriber; thousands of concurrent SSE clients exhaust connections. → Cap concurrent streams, prefer webhooks for scale.
- No load-shedding / graceful 503 under saturation. → Add concurrency limits + shed low-priority work.

## 4. What would fail under real users

- **Clinical safety**: substitutes are availability-scored, not contraindication-aware. Real users need interaction/allergy checks (today correctly deferred to MediFast, but the platform should expose interaction data).
- **Data correctness**: a wrong "in stock" sends a sick user to a pharmacy that has nothing. Real feeds + freshness SLAs are mandatory.
- **Privacy/compliance**: real deployments touch health context → need data-handling policy, audit logs, regional data residency.
- **Localization**: city/medicine coverage must match the real user base.
- **Abuse**: scraping inventory/pricing at scale → need quotas, API keys, anomaly detection.

---

## 5. Phased roadmap

### Phase 0 — Harden the foundation (done / in progress)
- ✅ Composed `/availability` endpoint with section-level degradation.
- ✅ Test suite runnable; ranking correctness; security guards (secret, per-subject rate limit).
- ☐ Add CI pipeline (lint + tests + compile) and a Mongo-backed integration test.

### Phase 1 — Real data + real ML (0–3 months)
- Wire ingestion (dataset-strategy.md) for one real drug master + one inventory feed.
- Replace heuristic forecast serving with the trained model; track MAPE/RMSE in Prometheus.
- Rebuild registry index from ingested `medicines`.
- Add medicine interaction/contraindication dataset (exposed as data, safety logic stays in consumers).

### Phase 2 — Scale + reliability (3–6 months)
- Split Redis failure domains; managed event bus.
- Redis-backed distributed rate limiter + per-tenant quotas + API keys.
- Read replicas; precomputed city-medicine aggregates; cursor pagination.
- Backup/restore runbooks; disaster-recovery drill.
- SLOs + alert rules + error budgets.

### Phase 3 — Platform / multi-tenant (6–12 months)
- Tenant isolation (data partitioning + quotas + billing metering).
- Service-to-service auth (mTLS or signed internal tokens).
- Secret manager + automated rotation.
- API deprecation policy + `/v2` with contract tests.
- Compliance posture (audit logs, data residency, data-handling policy).

---

## 6. Readiness scorecard

| Dimension | Now | After Phase 2 target |
|---|---|---|
| Production readiness | 7/10 | 9/10 |
| Integration readiness | 9/10 | 9/10 |
| Scale readiness | 5/10 | 8/10 |
| Data correctness | 4/10 (synthetic) | 8/10 (real + validated) |
| Security depth | 6/10 | 8/10 |

---

## 7. Biggest risks / opportunities (summary)

**Risks**
1. Serving synthetic data to real users (correctness/trust).
2. Single Redis failure domain + per-instance rate limiting at scale.
3. Heuristic forecast presented with model-like precision.

**Opportunities**
1. `/availability` makes MediAtlas a drop-in "pharmacy world model" for any AI app, not just MediFast.
2. The clean ingestion path means real feeds slot in without contract changes — fast path to a real product.
3. Event/webhook infrastructure enables proactive features (restock alerts, outbreak-driven demand) that competitors lack.
