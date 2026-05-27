# MediAtlas External API Guide

MediAtlas is an external pharmacy intelligence platform. It gives AI systems and healthcare apps operational context that they usually cannot get from public medicine knowledge alone:

- canonical medicine resolution from aliases, typos, symptoms, categories, manufacturers, and generics
- nearby inventory with stock, price, pharmacy, distance, confidence, forecast risk, substitutes, and trend
- demand forecasts and shortage signals
- substitute recommendations
- low-stock, restock, outbreak, demand-spike, and forecast events
- webhooks and live streaming subscriptions

MediAtlas is not a conversational assistant. External systems remain responsible for user memory, medical safety language, patient-specific reasoning, and final response generation.

## Authentication

Create a user, then login for a bearer token:

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"ai-client@mediatlas.local","password":"ClientPassword123!","role":"Consumer"}'

curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"ai-client@mediatlas.local","password":"ClientPassword123!"}'
```

Use the returned `access_token`:

```http
Authorization: Bearer <token>
```

## Medicine Understanding

Resolve free text before calling inventory APIs:

```bash
curl "http://localhost:8000/api/v1/medicine/resolve?q=Dol650" \
  -H "Authorization: Bearer $TOKEN"
```

Example response shape:

```json
{
  "query": "Dol650",
  "normalized_query": "dol650",
  "resolved_name": "Dolo650",
  "confidence": 1.0,
  "matches": [
    {
      "medicine_name": "Dolo650",
      "canonical_name": "Dolo650",
      "active_ingredient": "Paracetamol",
      "category": "fever",
      "aliases": ["dolo", "dolo 650", "dol650"],
      "brands": ["Dolo650", "Paracetamol", "Crocin", "Calpol", "Pacimol"],
      "symptoms": ["fever", "viralfever"],
      "substitutes": ["Paracetamol", "Crocin", "Calpol", "Pacimol"],
      "confidence": 1.0,
      "match_reason": "alias"
    }
  ]
}
```

Search can also start from symptoms:

```bash
curl "http://localhost:8000/api/v1/medicine/search?q=acidity" \
  -H "Authorization: Bearer $TOKEN"
```

Supported examples include `fever`, `cold`, `headache`, `pain`, `acidity`, and `diabetes`.

## Rich Inventory Lookup

```bash
curl "http://localhost:8000/api/v1/inventory?medicine=Dolo650&latitude=26.9124&longitude=75.7873&radius_km=5&page_size=5" \
  -H "Authorization: Bearer $TOKEN"
```

Response items include:

```json
{
  "medicine_name": "Dolo650",
  "canonical_medicine": "Dolo650",
  "generic": "Paracetamol",
  "brand": "Dolo650",
  "category": "fever",
  "stock": 22,
  "stock_status": "in_stock",
  "pharmacy": {
    "id": "pharm_0001",
    "name": "Care Pharmacy",
    "city": "Jaipur",
    "rating": 4.5,
    "delivery_available": true
  },
  "distance_km": 1.4,
  "price": 31.5,
  "availability_confidence": 0.77,
  "forecast_risk": 0.42,
  "forecast": "Moderate demand expected; monitor stock",
  "substitutes": ["Paracetamol", "Crocin", "Calpol"],
  "inventory_trend": "stable"
}
```

## Forecast

```bash
curl "http://localhost:8000/api/v1/forecast?medicine=Dolo650&city=Jaipur&horizon_days=7" \
  -H "Authorization: Bearer $TOKEN"
```

Use this when an AI answer needs shortage risk or future demand context.

## Substitutes

```bash
curl "http://localhost:8000/api/v1/substitute?medicine=Dollo&latitude=26.9124&longitude=75.7873" \
  -H "Authorization: Bearer $TOKEN"
```

Substitutes are scored by availability, price, distance, and side-effect similarity.

## Webhooks

Register durable event delivery:

```bash
curl -X POST http://localhost:8000/api/v1/webhooks/register \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "url":"https://my-app.example/webhooks/mediatlas",
    "events":["LowStockAlert","RestockCompleted","DiseaseOutbreak","DemandSpikeDetected","ForecastUpdated"],
    "secret":"shared-signing-secret"
  }'
```

Webhook deliveries include:

- `X-MediAtlas-Event`
- `X-MediAtlas-Delivery`
- `X-MediAtlas-Signature` when a secret is configured

## Live Stream Subscriptions

For interactive AI systems that want live updates while a process is running:

```bash
curl "http://localhost:8000/api/v1/events/stream?types=LowStockAlert,ForecastUpdated&timeout_seconds=300" \
  -H "Authorization: Bearer $TOKEN"
```

The stream uses Server-Sent Events:

```text
event: ForecastUpdated
data: {"event_id":"...","type":"ForecastUpdated","payload":{...}}
```

## Python SDK Flow

```python
from integrations.client_sdk import MediAtlasClient

with MediAtlasClient("http://localhost:8000") as client:
    client.login("ai-client@mediatlas.local", "ClientPassword123!")
    resolved = client.resolve_medicine("I have fever")
    medicine = resolved["resolved_name"]
    inventory = client.get_inventory(
        medicine=medicine,
        latitude=26.9124,
        longitude=75.7873,
        radius_km=5,
        page_size=5,
    )
    forecast = client.get_forecast(medicine, city="Jaipur")
    substitutes = client.get_substitutes(medicine, latitude=26.9124, longitude=75.7873)
```

## Live SDK Callback

```python
def on_event(event: dict) -> None:
    print(event["type"], event["payload"])

client.subscribe_events(
    callback=on_event,
    event_types=["LowStockAlert", "RestockCompleted", "ForecastUpdated"],
    timeout_seconds=300,
)
```

## AI System Flow

For a system like MediFast:

1. Use its own conversational layer to understand the user intent.
2. Call MediAtlas `/medicine/resolve` or `/medicine/search`.
3. Call `/inventory` with location for rich stock intelligence.
4. Call `/forecast` for shortage risk.
5. Call `/substitute` when stock is weak or unavailable.
6. Subscribe to webhooks or live stream events for future state changes.
7. Generate the final user response in the external system.

MediAtlas should remain the external intelligence backend; the AI system should remain the user-facing reasoning and safety layer.
