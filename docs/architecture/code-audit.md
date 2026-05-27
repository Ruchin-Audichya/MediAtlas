# MediAtlas Code Audit

Audit date: 2026-05-27

## Scope

This pass inspected the existing MediAtlas repository incrementally. It focused on startup consistency, API contracts, naming drift, duplicate logic, setup friction, integration boundaries, medicine intelligence, observability, and runnable verification.

## Issues Found

- Project naming was mixed across package metadata, Docker defaults, Grafana dashboards, Airflow connection names, frontend metadata, and documentation.
- Several FastAPI services did not expose uniform `/health`, `/status`, and `/readiness` endpoints.
- Request errors returned framework-default payloads instead of a consistent service-shaped error contract.
- Medicine lookup behavior depended on simple normalization only and did not handle aliases, symptoms, generic-to-brand mappings, or common typos.
- Gateway `/medicine/search` contract did not expose confidence, canonical names, aliases, or match reasons.
- Forecast and substitute services had service-local wrappers that duplicated shared intelligence implementations.
- Inventory lookup code could drift because medicine normalization existed in more than one place.
- Direct service APIs were not consistently protected with JWT role checks.
- Redis cache failures could break caller experience if not handled gracefully.
- Forecast event publication could fail the forecast API even after a prediction was produced.
- Webhook delivery consumer could stop on a malformed delivery message.
- Webhook signing stored a secret but previously did not use that secret directly for delivery signatures.
- Docker Compose and `.env.example` had inconsistent database names and service naming.
- The SDK documentation used an import style that did not match the packaged module.
- Frontend API calls required an environment variable even for the default local setup.
- Frontend TypeScript build lacked Vite environment type declarations.
- Resume metrics were previously presented as static example claims instead of measured values from local data.
- The Airflow DAG filename still used an old product name.
- Local development documentation predated the bootstrap scripts and health checks.

## Fixes Applied

- Standardized visible project naming to MediAtlas across package metadata, Docker Compose, `.env.example`, Grafana dashboards, Airflow connection naming, frontend metadata, README, and docs.
- Added shared health route installer and wired it into gateway, pharmacy, inventory, forecast, and substitute FastAPI apps.
- Added request ID middleware and structured JSON error handlers for HTTP, validation, and unhandled errors.
- Added a shared medicine registry with aliases, canonical normalization, symptom mappings, generic-to-brand mappings, manufacturer mappings, fuzzy matching, ranking, confidence scores, and resolve responses.
- Added `/api/v1/medicine/resolve` and upgraded `/api/v1/medicine/search` to return ranked medicine intelligence results.
- Updated inventory search, forecast, substitute scoring, and nearby pharmacy joins to use canonical medicine lookup.
- Collapsed duplicate forecast and substitute service logic into shared intelligence re-exports.
- Kept `shared.utils.geo.normalize_medicine_name` as a compatibility wrapper over the shared registry normalizer.
- Added JWT role enforcement to direct pharmacy, inventory, forecast, and substitute APIs.
- Added Redis TTL cache behavior with cache hit, miss, unavailable, and write-failed metrics.
- Made forecast event publication best-effort so forecast responses can still succeed when Redis event publishing is temporarily unavailable.
- Hardened webhook delivery consumption so malformed delivery messages are counted, logged, acknowledged, and do not stop the worker loop.
- Fixed webhook HMAC signing to use the registered shared secret.
- Added `bootstrap.py`, `setup.sh`, and `setup.bat` for one-command setup, seeding, startup, and health verification.
- Added `scripts/seed_medicines.py`, `scripts/demo_flows.py`, and `scripts/generate_resume_metrics.py`.
- Added external integration examples for Python, Node.js, TypeScript, FastAPI, Express, curl, and webhooks.
- Added a future MediFast AI integration guide that keeps MediFast separate and only communicates through MediAtlas APIs or SDK calls.
- Added interview, resume, STAR, deep-dive, and system-design documentation.
- Rewrote the README to describe product value, setup, APIs, architecture, demo scenarios, deployment, and recruiter-facing impact without claiming unmeasured metrics.
- Added `.gitignore` and a frontend `package-lock.json` for reproducible installation without committing build artifacts.
- Added Vite environment typing and a default local API base URL for frontend development.
- Upgraded Vite and the React plugin after `npm audit` reported a Vite/esbuild dev-server advisory.
- Renamed the Airflow DAG file to `mediatlas_warehouse_dag.py`.

## Verification

- Python syntax verification passed with:

```powershell
python -m compileall backend ml pipelines tests scripts load_tests bootstrap.py
```

- Frontend dependency install and production build passed with:

```powershell
npm ci
npm run build
```

- Frontend package audit passed with zero reported vulnerabilities:

```powershell
npm audit --omit=dev
```

- `pytest` was not executed because the bundled Python runtime in this workspace does not include `pytest` or the project dependency set. The repository setup path installs test dependencies via:

```powershell
setup.bat
```

or:

```bash
./setup.sh
```

## Remaining Risks

- Full Docker Compose startup was not executed in this workspace, so database container health, Airflow initialization, and cross-container network behavior still need a local Docker run.
- Python tests need to be run after installing the project with `pip install -e ".[dev]"`.
- The forecasting model metrics remain unavailable until model training writes `ml/models/metrics.json`.
- Resume metrics remain empty until seed data, simulation events, model training, and Locust reports exist locally.

## External Intelligence Pass

Additional fixes applied after the first audit:

- Rebuilt the medicine registry index so generic names map to multiple brands instead of overwriting earlier catalog entries.
- Expanded aliases, symptom mappings, category mappings, manufacturer indexing, generic-to-brand mappings, and substitute relationships.
- Added catalog coverage for common Indian brands such as `Omez`, `Pan 40`, `Glycomet GP`, `Cetzine`, `Pacimol`, `Telma AM`, `Eltroxin 50`, `Azee 500`, and `Aciloc`.
- Added rich inventory intelligence responses with canonical medicine, generic, brand, stock status, pharmacy summary, distance, price, availability confidence, forecast risk, substitutes, and trend.
- Added a reusable inventory enrichment helper shared by gateway and inventory service.
- Added `/api/v1/events/stream` for live Server-Sent Event subscriptions backed by Redis Streams.
- Extended the Python SDK with webhook registration, event iteration, and callback-based subscriptions.
- Added `scripts/validate_medicine_intelligence.py` to catch duplicate medicine names, alias collisions, invalid substitute links, empty substitute relationships, and malformed inventory stock fields.
- Added `docs/external-api-guide.md` for AI systems such as MediFast to consume MediAtlas as an external intelligence backend.
