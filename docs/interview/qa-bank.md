# MediAtlas + MediFast — Interview Q&A Bank

What interviewers actually ask in 2026 isn't "did you write this code yourself."
The AI bit is assumed. They ask why you made the calls you made, what you'd do
under failure, where the boundaries are, and what you'd ship next. This bank
groups the most likely questions into the categories interviews actually move
through, with crisp answers grounded in the real system.

> Use these as raw material. Each answer is honest, defendable, and tied to
> something that exists in the repo or a tradeoff you can explain. Don't
> memorize wording — internalize the *shape* of each answer.

---

## 1. Pitch + positioning (the first 60 seconds)

**Q. In one sentence — what is MediAtlas?**
A pharmacy world-model platform: a synthetic 10,000-pharmacy network with live inventory streams, demand and shortage forecasting, substitute scoring, drug knowledge, and a one-call AI-context API any AI app can plug into over HTTP or MCP.

**Q. What is MediFast?**
The conversational layer — a Telegram-first AI healthcare assistant that does the reasoning, RAG, memory, family context, and safety wording. It calls MediAtlas for operational facts.

**Q. Why are they two systems instead of one?**
Different responsibilities, different lifecycles, different consumers. MediFast is *what does the user mean*; MediAtlas is *what is happening in the pharmacy world*. Coupling them would have made MediAtlas un-reusable for any AI app that isn't MediFast, and made MediFast harder to evolve because every change would touch inventory code. Splitting them lets each be the best at one thing.

**Q. Who is MediAtlas for, beyond MediFast?**
Any AI app, agent, dashboard, or partner that needs operational pharmacy context. The contracts are stable, multi-tenant, and exposed over HTTP and MCP, so it works equally well for a Telegram bot, a Claude Desktop user, or a mobile app.

**Q. Is this real or simulated?**
Production-shaped synthetic. Real pharmacy APIs aren't generally available; the synthetic feed is wire-compatible with what real feeds will look like, so the moment authoritative data becomes available, the simulator is replaced and nothing downstream changes.

---

## 2. Boundaries and architecture decisions

**Q. What's the single most important design decision you'd defend?**
The boundary between the brain and the world model. MediAtlas has no LLM, no RAG, no memory, no orchestrator. It returns structured facts. MediFast does all the reasoning. That separation is enforced in code (no imports cross either way) and it's what makes both products independently valuable.

**Q. Why doesn't MediAtlas have its own RAG / LLM?**
Two reasons. First, single responsibility — once a data plane starts reasoning, it competes with the consumer's reasoning layer and you get conflicting answers. Second, reusability — adding an LLM would shape MediAtlas to one consumer's prompts and lose every other consumer.

**Q. Why is the AI Context Packet a single composed response instead of letting the client orchestrate?**
The product question — *"can the user get this medicine near them, and what should they know?"* — is one user intent. Forcing every consumer to call resolve → inventory → substitutes → forecast → drug-info means four timeouts, four failure modes, four sets of ranking and summary code in every client. Composing on the server keeps world-model logic inside the world model. The granular endpoints still exist for callers who want finer control.

**Q. What lives in `shared/intelligence/` and why?**
Every domain function — medicine resolution, inventory enrichment, forecasting, substitutes, drug knowledge, availability composer, AI context assembler. Each microservice imports from there instead of re-implementing. That's the single biggest defense against logic drift across services. A bug fix happens once.

**Q. Why microservices for what looks like one platform?**
They're independently deployable bounded contexts. Inventory has a simulator and high write volume; forecast is read-heavy; pharmacy is geo-heavy; substitute is graph-heavy. Splitting the runtime surface lets each scale and fail independently. The trade was operational cost (more services, more wiring), but the shared-intelligence library keeps the logic surface single-source.

**Q. Why FastAPI?**
Async by default, Pydantic v2 typed contracts end to end, OpenAPI for free, low ceremony for the kind of small, focused services we have. It also pairs well with Motor for async MongoDB and slowapi for rate limiting.

**Q. Why MongoDB for operational reads?**
Three reasons: native geospatial (`$geoNear` for nearby pharmacies), flexible inventory documents (varying fields per pharmacy without migrations), and trivial bulk upsert for the simulator. We use Postgres for the warehouse layers where SQL is the right fit.

**Q. Why Redis Streams for events instead of Kafka?**
Operational simplicity at this scale. Streams give us consumer groups, at-least-once semantics, persistence, and DLQ patterns without the Kafka operational tax. If we ever need true durability and replay across days, Kafka is a drop-in replacement for the event tier — the producer/consumer pattern is identical.

---

## 3. The AI Context Packet (the headline feature)

**Q. Walk me through what `/ai/context` actually returns.**
Resolved medicine identity, an availability section (ranked nearby inventory, scored substitutes, demand forecast), a drug-knowledge section (uses, side effects with frequency, contraindications, warnings, what it interacts with), an interactions section if the caller passed `also_taking`, a flat `facts[]` array of prompt-ready statements, and a summary block — `available_nearby`, `nearest_distance_km`, `shortage_risk`, `recommend_substitutes` — so the consumer doesn't re-derive the verdict.

**Q. Why is `facts[]` interesting?**
LLMs prompt better with prose than JSON. The packet has both: the structured fields for code, the `facts[]` for prompts. The order is deliberate — identity first, then availability, then drug context, then interactions, then disclaimer. The consumer can drop the array straight into a system prompt.

**Q. What happens if forecasting is slow?**
Each section has its own bounded budget. If forecast times out, that section returns `status: "degraded"` and the rest of the packet still returns. The top-level `partial: true` flag is set so the consumer can soften confidence in its reply.

**Q. What's the most dangerous misread of this packet?**
Treating `status: "degraded"` as `"no stock."` They're opposite. Degraded means *we couldn't check*, not *we checked and there's none.* The integration guide flags this explicitly because it's the easiest way to give a user a wrong answer.

**Q. What about `confidence`?**
We surface a 0–1 resolution confidence on the medicine. Below a threshold (currently 0.62) the packet returns no medicine identity rather than a guess. Querying inventory for a low-confidence resolution is the fast path to telling someone a medicine is unavailable when they meant a different medicine entirely.

---

## 4. Drug knowledge

**Q. Where do the drug facts come from?**
A versioned, provenanced JSON dataset (`backend/shared/data/drug_knowledge_seed.json`). Each monograph carries `source`, `source_rank`, and `last_updated`. The bundled seed is textbook-level pharmacology — enough to be useful out of the box. The ingestion script accepts higher-rank licensed datasets and merges them in without changing the API contract.

**Q. Why model interactions at the active-ingredient level?**
Because that's how interactions actually work. Interactions are properties of molecules, not brand names. Modeling them at the ingredient level means every brand inherits automatically, and combination drugs (Combiflam = Ibuprofen + Paracetamol, Pantocid DSR = Pantoprazole + Domperidone) get decomposed and their interactions surface for free. If you keyed by brand you'd need an entry for every brand-pair in the country.

**Q. How do you grade severity?**
`minor` / `moderate` / `major`, set explicitly in the dataset. The interaction engine sorts the most severe first, exposes `highest_severity` at the top, and the AI context summary promotes a moderate-or-worse interaction into `recommend_substitutes = true` so the consumer can branch without inspecting the full report.

**Q. Can MediAtlas tell a user it's safe to take two medicines together?**
No. It can return reference data and a severity grade. The consuming app combines that with the user's allergies, pregnancy, kidney function, other prescriptions — context MediAtlas doesn't have — and decides what to say. That distinction is in every drug response as a disclaimer.

**Q. What if the dataset is wrong?**
Provenance helps you find and fix it; severity grading and the ingredient-level model limit blast radius; the consuming app's safety layer is the second line of defense; and ingesting a higher-rank authoritative dataset overrides the seed. For production clinical use, a licensed source is non-negotiable.

---

## 5. Forecasting

**Q. Is the forecast a real model?**
It's a deterministic, explainable heuristic right now: a weighted blend of seasonality, weather scoring, holiday flags, current stock pressure, and active outbreak severity. The training pipeline and feature store exist — the trained model isn't yet in the serving path. The roadmap is to wire it in and track MAPE/RMSE in Prometheus. I deliberately don't market the heuristic numbers as model accuracy.

**Q. Why heuristic now?**
It's explainable ("rising demand because monsoon weather + active fever outbreak in Mumbai"), dependency-light, and demoable without an artifact. It also gives me a stable serving contract to ship the model behind once it's ready.

**Q. What do disease outbreaks have to do with forecasting?**
Outbreaks are first-class signals, not a forecast sub-feature. The simulator opens an outbreak in a city for an affected medicine set, marks severity, and the forecaster's outbreak signal multiplies expected demand and shortage risk. That's how you get realistic demand spikes — not random noise.

**Q. How does the forecast know about stock pressure?**
The forecaster aggregates current city-medicine inventory and folds it into expected demand. Low ambient stock combined with rising demand produces a higher `shortage_risk`. It's a deliberate coupling — the forecast is about what the *availability* will look like, not just demand in isolation.

---

## 6. Multi-tenancy and security

**Q. How does an external app authenticate?**
`Authorization: Bearer <token>` accepts three forms: a user JWT, an env-CSV bootstrap key (DR fallback), or a DB-backed API key (the multi-tenant path). The auth layer tries them cheapest-first.

**Q. How are API keys stored?**
Plaintext is shown exactly once at mint time. We persist `sha256(plaintext)` as a fingerprint plus a non-secret 11-char prefix for display. Lookup is by unique index on the fingerprint. Revocation flips `active=false`; auth checks active on every request.

**Q. How is rate limiting fair across tenants?**
Precedence: tenant id → JWT subject → client IP. If a tenant has multiple keys, they share one budget — that's the natural billing/quota unit. Behind a shared NAT, one noisy tenant can't starve another by exhausting an IP-based limit.

**Q. What happens if Mongo is briefly down?**
Auth degrades safely: the DB-backed key path returns "unauthenticated" rather than 5xx. The env-CSV bootstrap registry still authenticates trusted machine consumers, so a fresh deploy or a brief Mongo blip doesn't take MediFast offline.

**Q. Do you fail closed or open on a config mistake?**
Closed for security, open for non-critical features. Production-like environments refuse to start with a weak/default `JWT_SECRET_KEY` (fail-fast guard). Cache failures degrade silently to the underlying source (open). Event publishing is best-effort so a Redis blip doesn't fail the user-facing forecast call.

**Q. Where does PHI live?**
On the consuming app side. MediAtlas stores operational and pharmaceutical attribute data — pharmacies, inventory, drug facts. No patient identifiers, no medical history. That separation isn't just an architecture decision; it's a compliance posture.

---

## 7. Reliability and failure modes

**Q. What's your retry strategy?**
SDK side: bounded retries with exponential backoff for idempotent GETs. After `N` consecutive failures the circuit breaker opens and subsequent calls short-circuit to a fallback envelope for `circuit_reset_seconds` before a half-open retry. This is *deliberate* — clients shouldn't add their own aggressive retries on top because that defeats the breaker.

**Q. What's the SDK's fallback envelope?**
On full transport failure, the SDK returns `{ status: "unavailable", fallback: true, endpoint, reason, generated_at }` rather than raising. The consumer detects `status == "unavailable"` and answers from its own knowledge ("live availability couldn't be reached right now"). The platform stays answerable.

**Q. What happens to a poison message in the event stream?**
Bounded retries on the consumer; after the cap it moves to the dead-letter stream and a Prometheus counter increments. The webhook delivery consumer is hardened so a single malformed delivery message doesn't stop the worker loop.

**Q. How do you ensure at-least-once webhook delivery without duplicates breaking the consumer?**
Every delivery has an `X-MediAtlas-Delivery` id. Consumers should dedupe by that id. Combined with HMAC signing using the registered secret, you get at-least-once + integrity + replay protection.

**Q. What's the worst real-world failure you'd lose sleep over?**
Telling a sick user a medicine is in stock when it isn't. That's why availability is timestamped, distance is computed from real coordinates, the section degrades visibly when checks fail, and the integration guide is explicit about not interpreting `degraded` as `unavailable`.

---

## 8. Scale

**Q. What would break first at 100x traffic?**
Three things. The single Redis is one failure domain (cache + streams + webhook bus); under load, stream backpressure can evict cache. Per-instance slowapi means the effective rate limit scales with replica count. And `count_documents` on every paginated query is fine until inventory grows, at which point cursor-based pagination is the right move.

**Q. Concrete fixes?**
Split Redis (cache vs bus), move the limiter to a Redis-backed distributed limiter, switch hot endpoints to estimated counts or cursor pagination, add read replicas, precompute hot city-medicine aggregates in the feature warehouse, and cap concurrent SSE subscribers (prefer webhooks at scale).

**Q. What's the most expensive query right now?**
The geo `$geoNear` against 10k pharmacies inside a 50 km radius in dense cities, plus the inventory scan for medicines in those pharmacies. We mitigate with cache TTLs and small radius defaults, and the warehouse layer is where pre-aggregated city-medicine stats will live.

**Q. How do you keep the simulator from drowning the system?**
The simulator runs on a fixed cadence (~30 s), uses bulk upserts, and publishes events with `MAXLEN ~ 1M` so the stream is bounded. The forecast publish is best-effort — if Redis is slow, the forecast still returns to the caller.

---

## 9. AI app integration (the MediFast lens)

**Q. Why HTTP API + SDK for MediFast and not MCP?**
MediFast is a backend service, not an LLM client that auto-discovers tools. It needs typed contracts, streaming, webhooks, and a long-lived service identity. MCP shines for things like Claude Desktop discovering tools at runtime. We exposed both surfaces — same engine, different transports.

**Q. What's the smallest thing MediFast has to do to use MediAtlas?**
Set `MEDIATLAS_BASE_URL` and `MEDIATLAS_API_KEY`, then `MediAtlasEngine.from_env().context(q, latitude, longitude, city, also_taking=[...])`. One call. The Engine handles auth, retries, circuit breaking, and fallback envelopes.

**Q. Could MediFast just call the granular endpoints?**
Yes, and the docs preserve them. But the composed `/ai/context` is recommended because it gives one round trip, one timeout budget, server-side ranking, server-side summary, and section-level degradation. A consumer hand-orchestrating four calls is reinventing all of that, badly.

**Q. How does MediFast know what to trust?**
The integration guide spells out, field by field: trust resolution and category, trust availability when status is `ok`, treat shortage_risk as a hint not a guarantee, ignore degraded sections, never treat degraded as no stock. Plus a disclaimer is on every drug response.

**Q. How do you keep MediFast's reasoning out of MediAtlas?**
By contract. MediAtlas returns structured facts and a `facts[]` prose array. It does not generate user-facing text, dosage recommendations, allergy reasoning, or final answers. The disclaimer makes that explicit on every drug response.

---

## 10. Tradeoffs you'd defend in a design review

**Q. What's a decision you'd make differently if starting today?**
The naming of the `app/` package in each microservice. Every service has its own top-level `app` package, which is correct for runtime isolation but creates a pytest collision when you import two services in one process. The fix (a `load_service_module` helper that purges the cached `app` before switching service roots) is clean and documented, but a flat package layout would have avoided it entirely.

**Q. What did you intentionally not optimize?**
Forecast inference latency. The heuristic forecast is fast enough that profiling it is premature. Once the trained model is in the serving path, that's where I'll add a feature cache and a warm-path metric. Optimizing the heuristic now would just be moving slow-but-good-enough code around.

**Q. Where did you accept duplication?**
Almost nowhere — that's the point of the shared-intelligence pattern. The one place I have soft duplication is medicine truth: the in-process `MEDICINE_CATALOG` is authoritative and a Mongo `medicines` collection holds an analytics-only copy. That's documented as one-way: registry writes the Mongo copy, no read path uses it. The cost of strict deduplication (a Mongo round trip on every resolve) wasn't worth it.

**Q. How do you guard against logic drift between gateway and standalone services?**
By making them re-export from the shared intelligence module. The standalone forecast service's "inference" file is literally `from shared.intelligence.forecasting import DemandForecaster`. There's no second implementation to drift from.

**Q. What's the riskiest part of the system?**
The drug-knowledge dataset. It's the only place where we surface medical reference data, and the consuming app's safety layer depends on its accuracy. The mitigation is provenance, severity grading, the boundary contract (we serve facts, not advice), and a documented path to ingest authoritative licensed sources at higher `source_rank`.

---

## 11. Process and ownership

**Q. How do you know your changes don't break consumers?**
Three signals. A gateway contract test that asserts every advertised route is registered. A type-checked Pydantic schema layer that breaks loudly when the response shape changes. And the OpenAPI spec at `/openapi.json`, which is the canonical contract MediFast generates types from.

**Q. What did you write tests for, deliberately?**
The decisions that are easy to regress: ranking (clinical priority, not alphabetical), section-level degradation, summary promotion of interaction risk, multi-tenant rate-limit precedence (tenant > sub > IP), tenant-key isolation, JWT secret strength guard, MCP protocol handshake. Plus the contract test that the gateway exposes everything we say it does.

**Q. What did you intentionally skip writing tests for?**
End-to-end flows that need a live Mongo. They'll be added in CI behind a Mongo testcontainer. Locally the fakes cover the logic; the network and DB integration is what real CI exists for.

**Q. How do you onboard a new consumer in five minutes?**
`python -m mediatlas up` boots the platform, provisions a default tenant, mints an API key, and prints a copy-paste env block. The consuming app sets two env vars and is calling `/ai/context` on the first attempt.

---

## 12. The "tell me about a hard problem" answers

**Q. Tell me about a tricky bug you fixed.**
The medicine ranker was sorting by confidence then alphabetical name. For "body ache" that surfaced a topical gel above first-line oral medicines because alphabetical is arbitrary. The fix was to make tie-breaks deterministic *and* clinically sensible: curated priority within a symptom list, then real-world demand weight from the catalog, then name. I added a regression test that pinned the right top-3 for several common symptoms.

**Q. Tell me about a boundary you defended.**
A reviewer wanted MediAtlas to return user-facing prose ("Take Dolo with food, do not exceed 4g paracetamol/day") because it would make MediFast's job easier. I pushed back: that's medical advice in user-facing wording, and once we cross that line we own a safety layer we can't reason about (the user's allergies, pregnancy, other meds). The compromise was the `facts[]` array — prompt-ready statements that are *reference* facts, with a disclaimer in every response, and a section in the integration guide telling consumers their safety layer wraps these before showing them to a user.

**Q. Tell me about a design you'd describe as elegant.**
The shared-intelligence pattern. One module per domain (registry, enrichment, forecast, substitutes, drug knowledge), every microservice imports from there, the gateway composes them. Adding `/ai/context` was 200 lines of composition because all the parts already existed and were correct.

**Q. Tell me about an honest limitation.**
The forecast is a heuristic in the serving path. The trained model exists but isn't wired in. I deliberately don't claim model accuracy I haven't measured. The roadmap entry for "wire trained model + track MAPE/RMSE in Prometheus" is the honest fix.

---

## 13. The "what would you do next" answers

**Q. What's the next major feature?**
Wire `rate_limit_override` per tenant into slowapi at request time so plans can have custom quotas without code changes. The field is already on the tenant document; it just needs to be read at limit-evaluation time.

**Q. What's the highest-leverage small change?**
A per-tenant audit log — append-only, capped collection, one write per authenticated request. Every request already carries `request.state.tenant_id`. That single change unlocks usage analytics, abuse detection, and billing.

**Q. What would you build first if real pharmacy data became available?**
The ingestion adapter. The contracts are stable, the simulator is just one producer, the warehouse already has raw/clean/feature layers. A real feed becomes another producer that writes to the same schema. The downstream stays unchanged.

**Q. What about a v2 of the AI Context Packet?**
A `streaming: true` mode where the packet streams sections as they're ready (drug knowledge first, availability when geo is computed, forecast last). For very long-running context calls in interactive AI sessions that's a real UX win. v1 stays additive-stable; v2 ships behind `/v2`.

---

## 14. Quick-fire round (one-liners)

| Question | Answer |
|---|---|
| Async or sync? | Async; FastAPI + Motor + Redis async client. |
| MongoDB or Postgres? | Both. Mongo for operational (geo, flexible inventory), Postgres for warehouse SQL. |
| Why JWT and API keys? | JWT for human users (short-lived), API keys for machine consumers (long-lived, hashed). |
| Where's the LLM? | Not in MediAtlas. In the consuming app. |
| Where's the RAG? | Same. Not here. |
| What's `also_taking`? | The list of medicines a user is already on; powers interaction checks in one call. |
| Webhooks vs SSE? | Webhooks for durable async; SSE for live in-session updates. |
| Source of truth for medicines? | The in-process registry; Mongo holds an analytics copy only. |
| How does MediFast log in? | API key via `MEDIATLAS_API_KEY`. No login dance. |
| What does `partial: true` mean? | At least one section degraded; treat the rest as authoritative, soften confidence. |
| Where's the disclaimer? | On every drug response and at the top of the AI context packet. |
| What runs on first boot? | Containers, seeds, drug-knowledge ingestion, services, health checks, tenant + key provisioning. One command. |

---

## 15. Things worth saying out loud

- "It's two products by design, not by accident."
- "MediAtlas is reference and operational data — not advice."
- "Section-level graceful degradation, not all-or-nothing."
- "Same engine, two transports — HTTP and MCP."
- "Synthetic but production-shaped — contracts won't change when real feeds arrive."
- "Security fails closed on secrets, opens cleanly on cache."
- "I don't claim model accuracy I haven't measured."

The pattern that ties them all together: *honest about what's there, defendable
about why it's there, explicit about what's next.*
