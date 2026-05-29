# Multi-Tenancy: Tenants, API Keys, Per-Tenant Quotas

MediAtlas is now a multi-tenant platform. Any AI app (MediFast, partners,
research projects, internal tools) onboards as a **tenant** and authenticates
with one or more **API keys**. Per-tenant rate limiting and metrics are wired
in so one tenant cannot starve another.

This is the major step that turns MediAtlas from "MediFast's data layer" into
"a pharmacy world model anyone can plug into".

---

## Concepts

| Concept | Description |
|---|---|
| **Tenant** | A registered consumer of the platform. Has a stable id, a name, a contact email, a plan, and an optional rate-limit override. |
| **API key** | A long-lived bearer credential bound to a tenant. The plaintext is shown exactly once at mint time. We persist only `sha256(plaintext)` and a non-secret 11-char prefix. |
| **Role** | The tenant's effective role for authorization. `Service` is the default for machine consumers and grants the same read surface as `Consumer`. |
| **Key fingerprint** | `sha256:<hex>` of the plaintext. Returned by `whoami`/list endpoints so the client can confirm the platform sees the key it expects. |

There are now three accepted forms in the `Authorization: Bearer <token>` header:

1. **JWT** — for human users (admins, dashboards). Issued by `/auth/login`.
2. **Env-CSV service key** — bootstrap path (`MEDIATLAS_SERVICE_KEYS`) for first-boot or DR.
3. **DB-backed API key** — the multi-tenant path. Looked up in the `api_keys` collection.

The auth dependency tries them in cheapest-first order (JWT → env CSV → DB) so a typical API-key request only takes one Mongo lookup.

---

## Onboarding a tenant (admin flow)

```bash
# 1. Create tenant
curl -X POST http://localhost:8000/api/v1/tenants \
  -H "Authorization: Bearer $ADMIN_JWT" \
  -H "Content-Type: application/json" \
  -d '{"name":"medifast","contact_email":"ops@medifast.example"}'

# -> {"id":"tnt_3f2c…", "name":"medifast", "plan":"free", ...}

# 2. Mint a key (the plaintext is returned ONCE)
curl -X POST http://localhost:8000/api/v1/tenants/tnt_3f2c…/keys \
  -H "Authorization: Bearer $ADMIN_JWT" \
  -H "Content-Type: application/json" \
  -d '{"name":"medifast-prod","role":"Service"}'

# -> {"key":"ma_xxxxxxxxx…", "api_key":{"prefix":"ma_xxxxxxxx", "fingerprint":"sha256:…"}}

# 3. List keys (no plaintext)
curl http://localhost:8000/api/v1/tenants/tnt_3f2c…/keys \
  -H "Authorization: Bearer $ADMIN_JWT"

# 4. Revoke a key
curl -X DELETE http://localhost:8000/api/v1/tenants/tnt_3f2c…/keys/key_… \
  -H "Authorization: Bearer $ADMIN_JWT"
```

The very first time the platform boots, `python -m mediatlas up` runs
`scripts/provision_tenant.py` which creates a default tenant called
`medifast` and mints one key. The plaintext is printed exactly once with a
copy-paste env block. Subsequent runs are no-ops.

---

## Consuming the platform from a tenant

Recommended (zero-ceremony):

```python
import os
os.environ["MEDIATLAS_BASE_URL"] = "http://localhost:8000"
os.environ["MEDIATLAS_API_KEY"]  = "ma_xxxxxxxxx…"

from integrations.client_sdk import MediAtlasEngine

engine = MediAtlasEngine.from_env()
packet = engine.context("Dolo", latitude=19.076, longitude=72.8777, city="Mumbai")
```

The engine sees `MEDIATLAS_API_KEY`, installs it on the underlying client, and
skips the username/password login dance entirely. There is no refresh path
because API keys are long-lived; rotation is explicit (revoke + mint).

---

## Rate limiting precedence

`shared/security/rate_limit.py:rate_limit_key` keys requests in this order:

1. **`tnt:<tenant_id>`** if the request was authenticated by an API key.
   *Every key under one tenant shares one budget — the natural billing/quota unit.*
2. **`sub:<jwt_subject>`** if a JWT was presented.
3. **`ip:<remote_addr>`** for unauthenticated requests.

This means:

- A tenant with two keys cannot get 2× the budget by spreading load.
- One noisy tenant cannot exhaust the IP-based limit and starve others
  behind a shared NAT/proxy.
- A logged-in admin still gets their own bucket.

A future per-tenant `rate_limit_override` field on the tenant doc lets us hand out custom quotas per plan without changing code.

---

## Observability

Every request that authenticates with a tenant token increments
`mediatlas_tenant_requests_total{tenant_id, auth_type, outcome}`, on top of
the existing `mediatlas_http_requests_total` counter. That's enough for
per-tenant dashboards and quota alerting. `last_used_at` is stamped on the
key's Mongo doc so admin tooling can spot dormant keys.

---

## Security boundaries

- **Plaintext keys are never persisted** on the platform side. We store only the sha256 fingerprint and a non-secret prefix for display.
- **Revocation is fast.** `DELETE …/keys/{id}` flips `active=false`; auth checks `active` on every request.
- **Tenant deletion isn't supported** by the API yet. Suspending a tenant is the right move while audit data is still being retained — exposing destructive deletion is a roadmap item that needs scoping (key retention policy, event reattribution, etc.).
- **JWT path is unchanged.** Existing admin/user flows keep working.
- **Env-CSV registry stays as a bootstrap fallback** so the platform still authenticates trusted machine consumers when Mongo is briefly unavailable.

---

## What this unlocks (next on the roadmap)

- **Plans + quotas**: `rate_limit_override` is already on the tenant doc — wire it into the slowapi limit string per request to enforce plan-level rates.
- **Per-tenant audit log**: append every authenticated request (method, path, status, latency) to a `tenant_audit` capped collection.
- **Self-serve dashboard**: minimal React page on top of the tenant routes for key listing/rotation.
- **Webhooks per tenant**: route `WebhookManager.enqueue_event` deliveries to subscriptions owned by the same tenant only.

This stays inside the data-plane identity. Nothing here adds reasoning, RAG, or LLM behavior to MediAtlas.
