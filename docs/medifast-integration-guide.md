# MediFast ⇄ MediAtlas Integration Guide

This is the authoritative contract for how **MediFast AI** consumes **MediAtlas**.
It is the Mission 3 deliverable.

MediFast and MediAtlas are separate systems. MediAtlas never imports MediFast,
never stores MediFast data, and never generates conversational text. MediFast
calls MediAtlas over HTTP (directly or through the Python SDK) and remains the
sole owner of reasoning, memory, safety language, and the final user reply.

---

## 1. Division of responsibility

```
USER ──► MediFast (brain)                         MediAtlas (world model)
          ├─ entity extraction                     ├─ medicine resolution
          ├─ router / intent                       ├─ nearby inventory
          ├─ RAG + knowledge graph                 ├─ substitutes
          ├─ family / conversation memory          ├─ forecast / shortage risk
          ├─ Hinglish / Hindi understanding        ├─ events / webhooks
          ├─ safety layer + disclaimers            └─ machine-readable summary
          └─ final LLM response  ◄───── calls ─────┘
```

MediFast asks MediAtlas exactly one operational question: *"Can the user get this
medicine near them right now, and what should I know about it?"* Everything about
how to phrase the answer, what is safe to say, and what the user previously asked
stays in MediFast.

---

## 2. The one call you usually need: `/availability`

For the canonical flow ("Dolo near me", "I have fever and need medicine nearby"),
call the composed endpoint. It resolves the medicine and concurrently gathers
inventory, substitutes, and forecast in a single request.

```python
from integrations.client_sdk import MediAtlasClient

with MediAtlasClient("https://mediatlas.internal") as mediatlas:
    mediatlas.login("medifast-service@mediatlas.local", SERVICE_PASSWORD)
    ctx = mediatlas.get_availability(
        q="Dolo",                 # free text: brand, alias, typo, or symptom
        latitude=19.0760,
        longitude=72.8777,
        city="Mumbai",            # enables the forecast section
        radius_km=5,
        limit=10,
    )
```

### Response shape (trimmed)

```json
{
  "schema_version": 1,
  "generated_at": "2026-05-29T07:20:00Z",
  "query": "Dolo",
  "partial": false,
  "medicine": {
    "resolved_name": "Dolo650",
    "generic": "Paracetamol",
    "category": "fever",
    "confidence": 1.0,
    "match_reason": "alias"
  },
  "summary": {
    "available_nearby": true,
    "best_pharmacy_id": "ph_004212",
    "best_pharmacy_name": "Sharma Pharmacy",
    "nearest_distance_km": 1.2,
    "max_stock_nearby": 22,
    "shortage_risk": 0.42,
    "recommend_substitutes": false
  },
  "inventory": { "status": "ok", "total_in_radius": 37, "items": [ /* ranked */ ] },
  "substitutes": { "status": "ok", "items": [ /* scored */ ] },
  "forecast": { "status": "ok", "forecast": { "trend": "rising", "points": [ /* ... */ ] } }
}
```

### Why MediFast should prefer `/availability`

- **One round trip** instead of four → lower latency, simpler error handling.
- **One timeout budget** instead of four independent ones.
- **Pre-computed `summary`** → MediFast does not re-derive "is it available" or "should I offer alternatives".
- **Independent degradation** → if forecast is slow, you still get inventory.

You can still call the granular endpoints (`/medicine/resolve`, `/inventory`,
`/substitute`, `/forecast`) when you need finer control or want to parallelize
differently.

---

## 3. What MediFast should trust vs. ignore

| Field | Trust | Notes |
|---|---|---|
| `medicine.resolved_name`, `generic`, `category` | ✅ Trust | Deterministic registry output |
| `medicine.confidence` | ✅ Trust, act on it | If `< 0.62` the medicine is unresolved; ask the user to clarify rather than guessing |
| `summary.available_nearby` | ✅ Trust | Already accounts for in-stock filtering |
| `summary.recommend_substitutes` | ✅ Trust as a hint | True when unavailable OR shortage risk ≥ 0.70 |
| `inventory.items[].stock`, `distance_km`, `price` | ✅ Trust | Synthetic but internally consistent |
| `inventory.items[].availability_confidence`, `forecast_risk` | ✅ Trust as signals | Heuristic scores, good for ranking/wording, not guarantees |
| `forecast.forecast.points[].expected_demand` | ⚠️ Treat as directional | Heuristic forecast; use trend/shortage_risk, not exact numbers |
| Any section with `status == "degraded"` | ❌ Ignore | A downstream component failed; treat as "unknown", never as "none/empty" |
| Top-level `partial == true` | ⚠️ Note | At least one section degraded; soften confidence in the reply |

Critical rule: **`status: "degraded"` ≠ "no stock".** If `inventory.status` is
`degraded`, MediFast must not tell the user "nothing is available" — it should say
availability could not be checked right now, or retry.

`status` values: `ok` (data present), `empty` (query succeeded, nothing to show),
`degraded` (component failed/timed out and was skipped).

---

## 4. Error behavior

MediAtlas returns the consistent service-shaped error envelope on HTTP errors:

```json
{
  "status": "error",
  "service": "gateway-service",
  "request_id": "…",
  "error": { "type": "validation_error | http_error | internal_error", "message": "…" }
}
```

| HTTP | Meaning | MediFast action |
|---|---|---|
| 401 | Missing/invalid/expired token | Refresh token and retry once; if still 401, re-login |
| 403 | Role not permitted | Configuration error; do not retry, alert |
| 422 | Bad query params | Fix the request; do not retry blindly |
| 429 | Rate limited | Back off (see §6); honor `Retry-After` if present |
| 5xx | Server error | Retry with backoff via SDK; then fall back |

The SDK converts transport failures and exhausted retries into a **fallback
envelope** rather than raising:

```json
{ "status": "unavailable", "fallback": true, "endpoint": "/api/v1/availability", "reason": "…", "generated_at": "…" }
```

When MediFast sees `status == "unavailable"`, it should answer from its own
knowledge (medicine understanding, general guidance) and tell the user that live
pharmacy availability could not be reached.

---

## 5. Timeout behavior

- **SDK transport timeout**: `ClientConfig.timeout_seconds` (default 4.0s) per request.
- **Server section timeout**: each `/availability` section (inventory, substitutes, forecast) has a 3.5s budget; on timeout that section returns `degraded` while the others still return.
- **Recommended MediFast budget**: set the SDK timeout to 4–6s for `/availability`. Because sections degrade server-side, you rarely need to abort the whole call.

```python
from integrations.client_sdk import MediAtlasClient, ClientConfig

client = MediAtlasClient(ClientConfig(
    base_url="https://mediatlas.internal",
    timeout_seconds=5.0,
    max_retries=2,
    backoff_base_seconds=0.25,
    circuit_failure_threshold=5,
    circuit_reset_seconds=30.0,
))
```

---

## 6. Retry behavior

- The SDK retries idempotent GETs up to `max_retries` with exponential backoff (`backoff_base_seconds * 2**attempt`).
- After `circuit_failure_threshold` consecutive failures the **circuit breaker opens**; subsequent calls short-circuit to the fallback envelope for `circuit_reset_seconds` before a half-open retry.
- MediFast should **not** add its own aggressive retry loop on top — that defeats the breaker. One refresh-and-retry on 401 is the exception.

---

## 7. Streaming behavior (live updates)

For interactive sessions that want live stock/forecast changes while a process runs:

```python
def on_event(event: dict) -> None:
    # event["type"] in {LowStockAlert, RestockCompleted, DiseaseOutbreak, DemandSpikeDetected, ForecastUpdated}
    handle(event["type"], event["payload"])

client.subscribe_events(
    callback=on_event,
    event_types=["LowStockAlert", "ForecastUpdated"],
    timeout_seconds=300,
)
```

- Transport is Server-Sent Events (`text/event-stream`).
- The stream emits `ready` and periodic `heartbeat` frames; the SDK filters those out.
- On disconnect/timeout the SDK yields a single fallback envelope and stops; MediFast should re-subscribe if it still needs live updates.
- Use streaming for **session-scoped** liveness, not durable delivery.

---

## 8. Webhook behavior (durable updates)

For updates that must survive process restarts (e.g., "notify when this medicine restocks"):

```python
client.register_webhook(
    url="https://medifast.internal/webhooks/mediatlas",
    events=["LowStockAlert", "RestockCompleted", "DiseaseOutbreak", "DemandSpikeDetected", "ForecastUpdated"],
    secret="<32+ char shared secret>",
)
```

- Registration requires an **Admin** token.
- Deliveries are signed: verify `X-MediAtlas-Signature` (HMAC-SHA256 of the raw body using your secret) before trusting a payload.
- Headers: `X-MediAtlas-Event`, `X-MediAtlas-Delivery`, `X-MediAtlas-Signature`.
- Delivery is at-least-once with exponential backoff and a max attempt cap; make your handler idempotent using `X-MediAtlas-Delivery`.
- Respond `2xx` quickly; do heavy work asynchronously.

Choose **webhooks** for durable/async notifications and **SSE** for live in-session updates.

---

## 9. Reference end-to-end flow

```
User (Telegram): "mujhe bukhar hai, Dolo chahiye paas me"   # Hinglish
        │
MediFast: extract intent=find_medicine, symptom=fever, medicine=Dolo, needs_location=true
        │   (MediFast resolves Hinglish, family context, prior turns — its job)
        ▼
MediFast → MediAtlas.get_availability(q="Dolo", lat, lon, city="Mumbai")
        ▼
MediAtlas: resolve→Dolo650(Paracetamol); inventory(ranked); substitutes; forecast; summary
        ▼
MediFast: read summary → available_nearby=true, nearest=1.2km, shortage_risk=0.42
        │   compose reply, add dosage/safety disclaimer (MediFast safety layer)
        ▼
User sees: medicine, nearest pharmacies + stock, alternatives, "don't exceed dosage"
```

MediAtlas supplied the world-model facts. MediFast did all the understanding and
all the talking. That separation is the contract.

---

## 10. Drug knowledge (reference data)

Beyond availability, MediAtlas serves a **drug knowledge world model**: reference
facts about medicines and their combinations. This lets MediFast answer "what does
this do / what are the side effects / can I take these together?" without owning a
pharmacology dataset itself.

### Monograph: `GET /drug/info?q=`

```python
info = mediatlas.get_drug_info("Combiflam")
# info["active_ingredient"] == "Ibuprofen Paracetamol"
# info["is_combination"] is True ; info["components"] == ["Ibuprofen", "Paracetamol"]
# info["side_effects"] -> [{"effect": "acidity", "frequency": "common"}, ...]
# info["contraindications"], info["warnings"], info["uses"], info["interacts_with"]
```

Resolves brand/alias/typo/ingredient to active ingredient(s), decomposes
combination drugs, and returns merged uses, side effects (with frequency),
contraindications, warnings, dosage forms, and prescription status.

### Interaction check: `GET /drug/interactions?medicines=a,b,c`

```python
report = mediatlas.check_interactions(["Dolo650", "Combiflam", "Ecosprin 75"])
# report["highest_severity"] in {None, "minor", "moderate", "major"}
# report["interactions"] sorted with the most severe first
# report["unresolved"] lists any names that could not be resolved
```

Interactions are evaluated at the molecule level (so brands and combinations are
handled automatically) and graded `minor`/`moderate`/`major`.

### What MediFast should trust vs. own

| Field | Guidance |
|---|---|
| `side_effects`, `uses`, `contraindications`, `warnings` | ✅ Trust as reference facts to surface |
| `interactions[].severity`, `highest_severity` | ✅ Trust for triage/ordering |
| `unresolved` | ⚠️ Tell the user you couldn't identify those names; don't assume "safe" |
| `disclaimer` | Always present — reference data only |

Hard boundary: MediAtlas returns **reference data**, not patient-specific advice.
It does not know the user's allergies, pregnancy status, other conditions, or
current prescriptions. MediFast combines this reference data with its own family
memory and safety layer to produce the actual guidance and disclaimers the user
sees. Never present MediAtlas drug data to a user as a clinical recommendation
without MediFast's safety layer.

> The bundled dataset is a textbook-level reference seed for common medicines.
> For production clinical use, ingest an authoritative licensed source via
> `scripts/ingest_drug_knowledge.py` (see `docs/dataset-strategy.md`).
