# Future MediFast AI Connection Guide

MediFast AI is assumed to be a separate AI system. MediAtlas does not import from it, depend on it, or assume its internal implementation.

## What MediAtlas Provides

- Real-time pharmacy and inventory intelligence.
- Medicine normalization and typo-tolerant matching.
- Nearby stock lookup.
- Rich inventory intelligence with pharmacy, distance, price, confidence, forecast risk, substitutes, and trend.
- Substitute recommendations.
- Demand and shortage forecasting.
- Low-stock, outbreak, demand spike, restock, and forecast webhook or live stream events.

## Suggested MediFast Flow

User:

> I have fever. Can I get medicine nearby?

MediFast AI:

1. Use its own RAG, medicine knowledge graph, and family memory to understand context.
2. Call MediAtlas `/medicine/search?q=fever` or `/medicine/resolve?q=fever`.
3. Call `/inventory?medicine=Dolo650&latitude=...&longitude=...&radius_km=5`.
4. Call `/substitute?medicine=Dolo650&latitude=...&longitude=...`.
5. Call `/forecast?medicine=Dolo650&city=Mumbai`.
6. Subscribe to `/events/stream` or register a webhook for future stock changes.
7. Generate the final conversational response using MediFast's own policy and medical-safety logic.

## Python Example

```python
from integrations.client_sdk import MediAtlasClient


def enrich_availability_context(user_text: str, lat: float, lon: float, city: str) -> dict:
    with MediAtlasClient("http://localhost:8000") as mediatlas:
        mediatlas.login("medifast-service@mediatlas.local", "ServicePassword123!")
        matches = mediatlas.search_medicine(user_text, limit=3)
        medicine = matches[0]["medicine_name"] if matches else "Dolo650"
        return {
            "medicine_matches": matches,
            "inventory": mediatlas.get_inventory(medicine=medicine, latitude=lat, longitude=lon),
            "substitutes": mediatlas.get_substitutes(medicine, lat, lon),
            "forecast": mediatlas.get_forecast(medicine, city),
        }
```

MediAtlas returns infrastructure context. MediFast remains responsible for patient-specific reasoning, disclaimers, and final answer generation.

For full endpoint details, see `docs/external-api-guide.md`.
