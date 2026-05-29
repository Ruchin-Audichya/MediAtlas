# MediFast Consumer Guide

This guide is the recommended path for **MediFast** (and any other AI consumer
that owns memory, reasoning, conversation, and family context) to use
**MediAtlas** as its healthcare world model.

> **Companion docs**: `medifast-integration-guide.md` covers the existing
> `/availability` flow, error semantics, retries, webhooks, and SSE. This
> document focuses on what MediFast should consume from the **world model
> v2** (drug graph, patient safety, facts, combination intelligence,
> explainable pharmacy ranking, and the user-centric view) and what it
> should not duplicate.

---

## 1. Division of responsibility (recap)

```
USER ──► MediFast (brain)                         MediAtlas (world model)
          ├─ memory (long + short term)            ├─ medicine resolution
          ├─ reasoning + planning                  ├─ knowledge graph
          ├─ RAG + retrieval                       ├─ patient safety facets
          ├─ conversation state                    ├─ combination intelligence
          ├─ family context                        ├─ availability + ranking
          ├─ Hinglish/Hindi NLU                    ├─ forecast + shortage risk
          ├─ safety wording                        ├─ events / webhooks
          └─ final user-facing reply ◄── calls ────┘
```

MediAtlas is **stateless from MediFast's point of view**: every call carries
all the context MediAtlas needs (query, location, also-taking list). MediAtlas
never stores conversation, never identifies a user, and never crafts user
wording.

---

## 2. The one call MediFast usually needs: `GET /api/v1/ai/context`

For most chat turns, this is the only call. It returns the **AI Context Packet
v2**, a single sophisticated shape that bundles:

- `medicine` — resolved identity (canonical name, generic, category, confidence)
- `summary` — pre-computed machine-readable verdict
- `availability` — nearby inventory, ranked, with substitutes and forecast
- `drug` — uses, side effects, contraindications, warnings, dosage forms
- `interactions` — pairwise drug-drug across `also_taking`
- `safety` — patient-safety facets (food/alcohol/pregnancy/elderly/driving/...)
- `facts` — flat, prompt-ready statements
- `meta` — confidence, sections degraded, request id, elapsed ms

```python
from integrations.client_sdk.engine import MediAtlasEngine

engine = MediAtlasEngine.from_env()  # auto-auth from env
packet = engine.context(
    q="Dolo",
    latitude=19.0760,
    longitude=72.8777,
    city="Mumbai",
    also_taking=["Combiflam", "Ecosprin 75"],
    radius_km=5,
    limit=10,
)
```

Section-by-section degradation is preserved. `packet["meta"]["sections_degraded"]`
lists the names of any sections that timed out or failed; treat those as
**unknown**, never as "no data" or "safe".

### Backward compatibility
The packet is **schema_version 2**. Existing v1 consumers continue to work:
`safety` is additive and optional, `meta.confidence` is new and additive,
nothing was renamed or removed.

---

## 3. What MediFast SHOULD consume

### 3.1 The packet's `summary` (always trust)
- `available_nearby` — gate availability replies
- `best_pharmacy_*` and `nearest_distance_km` — for the "go to X" mention
- `recommend_substitutes` — rolls up "no stock OR shortage risk OR moderate+ interaction"
- `shortage_risk` (0..1) — directional, not exact

### 3.2 The packet's `facts` (drop into prompts)
Use this list directly in the `Reference facts` section of an LLM prompt.
Each line is a faithful, verifiable restatement of monograph data. No need to
re-format `drug.side_effects` or `drug.warnings` yourself — that's already done.

### 3.3 The packet's `safety` (patient-safety facets)
Categorized warnings split into:
- `common_side_effects` vs `serious_side_effects`
- `food_interactions`, `alcohol_interactions`
- `pregnancy_warnings`, `breastfeeding_warnings`
- `elderly_warnings`, `pediatric_warnings`, `driving_warnings`
- `pregnancy_safety`, `breastfeeding_safety`, `driving_safety` ∈ {`safe`, `caution`, `avoid`, `unknown`}

> **`unknown` is the honest answer when the source data is silent.** Do not
> interpret an empty bucket as "safe".

### 3.4 The packet's `availability.inventory.items`
Each item already includes `availability_confidence`, `forecast_risk`,
`distance_km`, and `inventory_trend`. Use these for ranking; MediAtlas already
sorted them.

### 3.5 Specialized endpoints when you need more

| When MediFast wants… | Call |
|---|---|
| A render-ready chat-bubble shape | `GET /api/v1/ai/context/user-view` |
| Just the patient-safety facets | `GET /api/v1/drug/safety?q=` |
| A combination breakdown ("why does Combiflam contain X?") | `GET /api/v1/drug/combination?q=` |
| A flat fact sheet for RAG | `GET /api/v1/drug/facts?q=` |
| The graph view ("what is this related to?") | `GET /api/v1/drug/graph?q=&depth=` |
| Explainable pharmacy ranking ("why is this pharmacy first?") | `GET /api/v1/pharmacy/ranking?medicine=&lat=&lon=` |

All of these are read-only, idempotent GETs with the same auth surface.

---

## 4. What MediFast SHOULD NOT duplicate

MediFast already does these things; do not re-implement them inside MediAtlas
calls or wrap them in a second layer:

| MediFast already owns | Don't ask MediAtlas to… |
|---|---|
| Memory & conversation state | Carry session ids or remember prior queries — every call is stateless |
| User identity & family context | Identify users — pass identity-free queries; user identity stays in MediFast |
| Patient-specific reasoning | Decide if a medicine is "safe for this user" — MediAtlas returns reference data only |
| LLM response composition | Generate user-facing prose — MediAtlas returns structured facts and short statements only |
| Hinglish / Hindi NLU | Normalize natural language — MediAtlas does typo-tolerant medicine resolution, not full NLU |
| RAG retrieval over MediFast's own docs | Be a vector store — `facts[]` is for prompts, not embeddings |
| Safety disclaimers in user wording | Add disclaimers to its responses — MediAtlas marks reference data and lets MediFast wrap the wording |
| Final user reply | Return text that's already addressed to the user — MediFast owns voice/tone |

---

## 5. How to use the packet — recommended flow

```python
packet = engine.context(q=user_query, latitude=lat, longitude=lon, city=city, also_taking=meds)

# 1. Gate the response on confidence.
if packet["medicine"]["resolved_name"] is None or packet["medicine"]["confidence"] < 0.62:
    # Ask the user to clarify — do not guess.
    return mediafast.ask("I couldn't identify that medicine — can you confirm the name?")

# 2. Read the summary for branching decisions.
summary = packet["summary"]
if summary["available_nearby"]:
    primary = summary["best_pharmacy_name"]
else:
    # Recommend substitutes from the packet, not from your own catalog.
    alternatives = packet["availability"]["substitutes"]["items"][:3]

# 3. Check interactions before suggesting.
if packet["interactions"]["highest_severity"] in {"moderate", "major"}:
    # Surface the alert with MediFast's safety wording.
    alert = packet["interactions"]["interactions"][0]

# 4. Drop facts directly into the LLM prompt.
prompt += "\nReference facts:\n- " + "\n- ".join(packet["facts"])

# 5. Honor degradation.
for degraded in packet["meta"]["sections_degraded"]:
    # Soften the user-facing wording for the corresponding section.
    pass
```

---

## 6. Confidence & provenance

`packet.meta.confidence` is a derived 0..1 score that blends:
- resolution confidence (typo-tolerance, alias match),
- the `source_rank` of the underlying monographs (1 = bundled seed, higher = authoritative),
- a haircut for any degraded section.

Treat low confidence as a signal to **soften wording** and **ask the user to
confirm**, never to discard the packet.

The bundled seed is textbook-level reference data. For a production deployment
where MediFast may surface patient-impacting guidance, ingest an authoritative
licensed source (RxNorm / openFDA / DrugBank / national formulary) at a higher
`source_rank` so it wins on collision; the packet's confidence will rise
automatically without any code change in MediFast.

---

## 7. The "user-centric view" endpoint (chat-render shortcut)

For chat UIs where MediFast wants to render the result with **minimal
formatting work**, call `GET /api/v1/ai/context/user-view`. It returns the
small ordered shape:

```json
{
  "one_liner": "Dolo650 is available nearby at Sharma Pharmacy (1.2 km).",
  "available_nearby": true,
  "best_pharmacy": { "name": "...", "distance_km": 1.2, "stock": 22, "delivery_available": false },
  "nearby_pharmacies": [ /* up to 3 */ ],
  "alternatives": [ { "medicine": "Crocin", "why": "good local availability", "available_nearby": true } ],
  "must_know_warnings": ["Do not exceed recommended daily dose."],
  "common_side_effects": ["nausea (uncommon)", "rash (rare)"],
  "interaction_alert": "Combiflam + Ecosprin can interact (moderate). ...",
  "interaction_urgency": "medium",
  "prescription_required": false,
  "shortage_warning": null,
  "tip": null,
  "disclaimer": "Information shown is reference data..."
}
```

Use this when the user's intent is clearly transactional ("Can I get X?") and
you want to skip the structural transformations entirely.

---

## 8. Latency & timeout budget

- **End-to-end p95 budget** (recommended for MediFast): **3 seconds**.
- **SDK transport**: 4–6s timeout, with retries and circuit breaker built in.
- **Server section budget**: 3.5s per section; on timeout the section is marked
  `degraded`, the rest of the packet still returns.
- **Cache**: `/availability` is cached for 90s, `/forecast` for 30 minutes,
  `/inventory` for 2 minutes. Repeated calls during a conversation are cheap.

If you need sub-second latency, prefer the user-centric view (skips the rich
structural payload) and pin `radius_km` and `limit` aggressively.

---

## 9. What's coming next

- Higher-rank dataset ingestion via `scripts/ingest_drug_knowledge.py --source DrugBank --source-rank 3 --write` (see `docs/dataset-strategy.md`).
- Disease / condition entities (currently we expose symptoms but not diseases).
- ATC code mappings on monographs.
- Severity-graded interaction evidence levels.

These are additive — none of them will break the v2 packet shape MediFast
already consumes.
