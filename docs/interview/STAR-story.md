# STAR Story

## Situation

Medicine availability is fragmented across pharmacies, and real pharmacy APIs are not available for portfolio projects.

## Task

Build a realistic infrastructure system that demonstrates backend engineering, data engineering, ML, and distributed systems skills.

## Action

I built MediAtlas with synthetic pharmacy generation, inventory simulation, event streams, forecasting, substitute recommendations, auth, webhooks, caching, monitoring, load tests, and integration SDKs.

## Result

The system demonstrates how an external healthcare AI product could retrieve live availability, shortage risk, substitute options, and demand forecasts without coupling to MediAtlas internals.


---

# STAR Story 2 — Integration Readiness

## Situation

MediAtlas was meant to power a separate conversational AI (MediFast), but a
consumer had to make four sequential API calls (resolve → inventory → substitute →
forecast) to answer one user intent ("Dolo near me"). That meant four timeouts,
four failure modes, and ranking/summary logic leaking into every client. The test
suite also could not run because two microservices both defined a top-level `app`
package and collided under pytest.

## Task

Make MediAtlas a drop-in "pharmacy world model" any AI app can consume in one call,
without coupling the two systems or duplicating MediFast's reasoning — and get the
test suite green so the work was verifiable.

## Action

- Built a composed `/availability` endpoint backed by an `AvailabilityIntelligenceService`
  that reuses the existing registry, enrichment, substitute, and forecast components
  (no duplication), gathers sections concurrently, and degrades each section
  independently with explicit `ok`/`empty`/`degraded` status.
- Fixed a clinically-wrong ranking tiebreaker (alphabetical → curated priority +
  demand weight) so first-line medicines rank above niche options.
- Repaired test isolation with a `load_service_module` helper that purges the cached
  `app` package before importing each service.
- Hardened security: a startup guard that refuses weak JWT secrets in production-like
  environments, and per-subject rate limiting instead of IP-only.
- Added an SDK `get_availability()` one-call method and documented every
  fallback/error/timeout/retry/streaming/webhook behavior.

## Result

MediFast now gets the full availability picture in one round trip with a
machine-readable summary, while MediAtlas stays strictly a world model. The test
suite went from "cannot collect" to 27 passing tests, and the integration-readiness
score moved to 9/10.
