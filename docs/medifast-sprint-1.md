# MediAtlas <-> MediFast — Sprint 1 Reference

This document captures the v1 contract that landed in
`feat/medifast-integration-sprint-1`. It exists so the MediFast workspace
has one canonical place to read the auth header set, error codes, alias
paths, and webhook signing rules without scrolling the handshake thread.

OpenAPI 3.1 lives at `/openapi.json` and is the ultimate source of truth
for shapes. This file is the human-readable companion.

## Base URL

| Environment | URL |
|-------------|-----|
| Dev (local) | `http://localhost:8000` |
| Prod        | TBD; sent before prod cutover |

All MediFast traffic uses the `/api/v1/...` prefix unless explicitly noted.

## Auth headers (every request)

```
Authorization: Bearer <MEDIATLAS_API_KEY>
X-Client: medifast
X-Request-Id: <uuid v4 per call>
```

- `Authorization` accepts a user JWT or a service key on the same header.
  Service keys come from the env-CSV registry `MEDIATLAS_SERVICE_KEYS`
  (entries are `name:sha256_fingerprint_hex:role`). Plaintext keys are
  never stored on this side.
- `X-Client` toggles the external error envelope shape (see below).
- `X-Request-Id` is echoed back on the `X-Request-ID` response header
  and embedded in structured logs.

The response always includes `X-Service-Name`, `X-Response-Time-ms`, and
`X-Request-ID`. When the call authenticated via a service or API key,
`X-Key-Fingerprint: sha256:<hex>` is also returned so the consumer can
confirm end-to-end which key MediAtlas resolved their bearer token to.

`GET /api/v1/auth/whoami` returns the same identity in JSON form.

## Error envelope (X-Client present)

```json
{
  "error": {
    "code": "VALIDATION | AUTH | FORBIDDEN | NOT_FOUND | RATE_LIMITED | UPSTREAM | INTERNAL",
    "message": "human-readable message",
    "request_id": "<echoed>"
  }
}
```

| HTTP status | code |
|-------------|------|
| 400 / 409 / 422 | `VALIDATION` |
| 401 | `AUTH` |
| 403 | `FORBIDDEN` |
| 404 | `NOT_FOUND` |
| 429 | `RATE_LIMITED` (with `Retry-After` header) |
| 502 / 503 / 504 | `UPSTREAM` |
| 500 | `INTERNAL` |

Internal callers (no `X-Client` header) keep the original verbose
envelope used by the operations console and SDK; nothing changes for
them.

## Endpoint surface

### Primary call

```
GET /api/v1/ai/context
    ?q=<medicine>
    &latitude=...&longitude=...&radius_km=5
    &city=...
    &also_taking=Pregabalin,Atorvastatin
    &include_availability=true
    &include_drug=true
    &include_interactions=true
    &limit=10
```

Returns the composed `AIContextPacket` (resolution + availability + drug
knowledge + interactions + prompt-ready `facts[]`). Sections degrade
independently; check `meta.partial` and `meta.sections_degraded`.

### MediFast aliases

| Alias | Canonical |
|-------|-----------|
| `GET /api/v1/inventory/search` | `GET /api/v1/inventory` |
| `GET /api/v1/substitutes`      | `GET /api/v1/substitute` |
| `GET /api/v1/normalize?query=` | `GET /api/v1/medicine/resolve?q=` |
| `GET /api/health`              | compact `{ status, version, deps, timestamp }` |

### Direct subcalls (use as fallback for cheap follow-ups)

```
GET /api/v1/availability     # composed: resolution + nearby + substitutes + forecast
GET /api/v1/medicine/resolve # canonical resolution only
GET /api/v1/drug/info        # monograph
GET /api/v1/drug/interactions
GET /api/v1/forecast
```

### Identity

```
GET  /api/v1/auth/whoami
POST /api/v1/auth/login        # user JWT path (not used by MediFast)
POST /api/v1/auth/refresh
```

## Curl examples

```bash
# Identity check (confirms key fingerprint)
curl -i \
  -H "Authorization: Bearer $MEDIATLAS_API_KEY" \
  -H "X-Client: medifast" \
  -H "X-Request-Id: $(uuidgen)" \
  http://localhost:8000/api/v1/auth/whoami

# Single-shot AI context packet for one user turn
curl -s \
  -H "Authorization: Bearer $MEDIATLAS_API_KEY" \
  -H "X-Client: medifast" \
  -H "X-Request-Id: $(uuidgen)" \
  "http://localhost:8000/api/v1/ai/context?q=Dolo%20650&latitude=26.9124&longitude=75.7873&city=Jaipur&also_taking=Pregabalin&limit=10"

# Inventory search alias
curl -s \
  -H "Authorization: Bearer $MEDIATLAS_API_KEY" \
  -H "X-Client: medifast" \
  "http://localhost:8000/api/v1/inventory/search?medicine=Dolo650&latitude=26.9124&longitude=75.7873&radius_km=5"

# Normalize alias
curl -s \
  -H "Authorization: Bearer $MEDIATLAS_API_KEY" \
  -H "X-Client: medifast" \
  "http://localhost:8000/api/v1/normalize?query=montek+lc"

# Compact health (works without auth)
curl -s http://localhost:8000/api/health
```

## Rate limiting

Defaults are configurable per env via `API_RATE_LIMIT` (slowapi syntax).
Rate-limit key is the JWT subject when present, otherwise the API-key
name from the env registry, otherwise the source IP. Each principal
gets its own bucket so MediFast cannot starve other consumers.

429 responses include `Retry-After` (seconds).

## Webhook signing (Sprint 2)

This is captured here for completeness; the registration endpoint
ships in Sprint 2.

```
Header  X-MediAtlas-Signature: sha256=<hex>   # over the raw request body
Header  X-MediAtlas-Timestamp: <unix-seconds>  # reject if skew > 300s
```

Retries: up to 5 with exponential backoff and jitter, idempotent by
`event.id`. Public envelope uses snake_case and the normalized event
taxonomy:

| MediFast type | MediAtlas type_internal |
|---------------|-------------------------|
| `stock.available` | `StockUpdated` |
| `stock.low`       | `LowStockAlert` |
| `forecast.spike`  | `DemandSpikeDetected`, `ForecastUpdated` |
| `alert.matched`   | (subscription matcher fires) |
| `substitute.suggested` | (recommendation flow) |

## Schema and versioning

- Top-level `schema_version: 1` is set on every response that carries one.
- Additive changes ship as `1.1.x` (new optional fields). Enum additions
  are telegraphed before the OpenAPI bump so consumers can extend their
  Zod / typed-client enums first.
- Breaking changes ship as `/api/v2/...`; v1 stays stable.

## Snake_case on the wire

All request and response bodies use `snake_case`. MediFast converts to
`camelCase` at its domain boundary in `mediatlasMapper.js`; MediAtlas
does no casing translation.
