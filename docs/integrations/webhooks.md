# Webhooks

External systems can register HTTPS endpoints to receive MediAtlas infrastructure events.

## Register

`POST /api/v1/webhooks/register`

Requires an Admin JWT.

```json
{
  "url": "https://my-app.com/webhook",
  "events": [
    "LowStockAlert",
    "RestockCompleted",
    "DiseaseOutbreak",
    "DemandSpikeDetected",
    "ForecastUpdated"
  ],
  "secret": "optional-shared-secret"
}
```

Deliveries are queued in Redis Streams and retried with exponential backoff. Failed deliveries are marked in MongoDB after repeated attempts.

Current maintained examples live in `docs/integration/webhooks.md`.
