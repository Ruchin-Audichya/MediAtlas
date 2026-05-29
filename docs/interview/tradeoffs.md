# Engineering Tradeoffs

Senior interviews probe *why*, not just *what*. These are the decisions in
MediAtlas worth defending, each with the alternative I rejected and why.

## 1. Composed `/availability` endpoint vs. client-side orchestration

**Decision:** Add one server-side endpoint that composes resolution + inventory +
substitutes + forecast and returns a machine-readable summary.

**Alternative:** Let each consumer (MediFast) call the four granular endpoints and
assemble the result itself.

**Why composed:** The product question ("is this medicine available near me?") is a
single user intent. Forcing every consumer to orchestrate four calls duplicates
latency, multiplies failure modes (four timeouts), and pushes ranking/summary logic
into every client. Composition keeps the world-model logic in the world model.

**Cost I accepted:** A fan-out endpoint is heavier per request and needs careful
degradation. I mitigated with per-section timeouts, independent degradation
(`status: degraded`), and a short cache TTL. The granular endpoints still exist for
consumers that want finer control.

## 2. Shared-intelligence library vs. per-service logic

**Decision:** All domain logic lives in `shared/intelligence`; services re-export it.

**Alternative:** Each microservice owns its own copy of forecasting/substitutes/etc.

**Why shared:** With true per-service copies, the gateway and the standalone
forecast service would drift. One source of truth means a bug is fixed once.

**Cost:** Services are not fully independent deployables of *logic* — they share a
library version. For this scale that is the right tradeoff; at true org scale I'd
publish the shared library as a versioned package.

## 3. Section-level degradation vs. all-or-nothing

**Decision:** `/availability` returns partial results with explicit per-section status.

**Alternative:** Fail the whole request if any component fails.

**Why partial:** A user asking "Dolo near me" is far better served by "here's the
stock, forecast unavailable" than by a 500. The explicit `degraded` status prevents
the dangerous misread of "degraded" as "no stock".

**Cost:** Consumers must handle three states (`ok`/`empty`/`degraded`). Documented in the integration guide.

## 4. Demand-weight tiebreaker vs. alphabetical

**Decision:** Rank symptom matches by confidence, then curated clinical priority, then real-world demand weight.

**Alternative (original):** confidence then alphabetical name.

**Why:** Alphabetical is arbitrary and clinically wrong — it surfaced a topical gel
above first-line oral medicines for "body ache". Demand weight is a meaningful,
deterministic signal.

**Cost:** Demand weight is a curated heuristic, not learned. Good enough for ranking; flagged for replacement by a learned ranker with real data.

## 5. Heuristic forecast in the serving path vs. trained model

**Decision (current):** Serve a heuristic forecast (season/weather/holiday/outbreak/stock-pressure).

**Why for now:** It's explainable, dependency-light, and demoable without a trained
artifact. The training code exists in `ml/training`.

**Cost / honesty:** It is not a learned model. The roadmap wires the trained model
into inference and tracks MAPE/RMSE. I deliberately do **not** present heuristic
numbers as model accuracy.

## 6. Synthetic data vs. real feeds

**Decision:** Synthetic but production-shaped data, with contracts that real feeds can replace.

**Why:** Real pharmacy APIs aren't accessible; synthetic data still exercises every
backend/data/ML pattern.

**Cost:** Correctness can't be claimed for real users. The dataset strategy
documents the exact path to swap synthetic producers for real feeds without
changing API contracts.

## 7. JWT secret startup guard vs. silent default

**Decision:** Fail fast in production-like envs when the secret is weak/default; keep the convenient default for local/test.

**Why:** A working weak default is how insecure deploys happen silently. Failing
fast turns a latent security hole into a loud, fixable startup error — while keeping
one-command local setup.

**Cost:** A misconfigured `APP_ENV` could block startup. Acceptable: failing closed on secrets is the safe default.
