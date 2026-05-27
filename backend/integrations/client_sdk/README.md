# MediAtlas Client SDK

This SDK is intentionally generic. It does not import or assume MediFast AI internals. Any external system can use it over HTTP with a MediAtlas access token.

## Example

```python
from integrations.client_sdk import MediAtlasClient

with MediAtlasClient("http://localhost:8000") as client:
    client.register("demo@mediatlas.local", "DemoPassword123!", role="Consumer")
    client.login("demo@mediatlas.local", "DemoPassword123!")
    nearby = client.get_nearby_pharmacies(
        latitude=19.076,
        longitude=72.8777,
        medicine="Dolo650",
    )
```

If an endpoint is unavailable, methods return a graceful fallback:

```json
{
  "status": "unavailable",
  "fallback": true,
  "endpoint": "/api/v1/forecast",
  "reason": "timeout",
  "generated_at": "2026-05-27T00:00:00Z"
}
```

## Reliability

- Per-request timeout.
- Bounded retries.
- Exponential backoff.
- Circuit breaker after repeated failures.
- Endpoint-specific fallback responses.

## Live Events

Register a durable webhook:

```python
client.register_webhook(
    "https://my-app.example/webhooks/mediatlas",
    events=["LowStockAlert", "RestockCompleted", "DiseaseOutbreak"],
    secret="shared-signing-secret",
)
```

Subscribe to live server-sent events:

```python
def on_event(event: dict) -> None:
    print(event["type"], event["payload"])

client.subscribe_events(
    callback=on_event,
    event_types=["LowStockAlert", "ForecastUpdated"],
    timeout_seconds=300,
)
```
