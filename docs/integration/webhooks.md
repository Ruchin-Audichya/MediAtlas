# Webhook Integration

Register a webhook with an Admin token:

```bash
curl -X POST http://localhost:8000/api/v1/webhooks/register \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -d '{
    "url":"https://my-app.example.com/mediatlas/webhook",
    "events":["LowStockAlert","RestockCompleted","DiseaseOutbreak","DemandSpikeDetected","ForecastUpdated"],
    "secret":"change-this-shared-secret"
  }'
```

Webhook receiver payloads include:

- `X-MediAtlas-Event`
- `X-MediAtlas-Delivery`
- `X-MediAtlas-Signature` when a secret is configured

Example receiver:

```js
app.post("/mediatlas/webhook", express.json(), (req, res) => {
  console.log(req.header("X-MediAtlas-Event"), req.body);
  res.sendStatus(204);
});
```

For live, non-durable subscriptions, use the event stream endpoint:

```bash
curl "http://localhost:8000/api/v1/events/stream?types=LowStockAlert,ForecastUpdated&timeout_seconds=300" \
  -H "Authorization: Bearer $TOKEN"
```

The Python SDK wraps this as `iter_events(...)` and `subscribe_events(callback=...)`.
