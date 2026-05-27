# curl Examples

Register:

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"curl-demo@mediatlas.local","password":"DemoPassword123!","role":"Consumer"}'
```

Login:

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"curl-demo@mediatlas.local","password":"DemoPassword123!"}' \
  | python -c "import json,sys; print(json.load(sys.stdin)['access_token'])")
```

Inventory lookup:

```bash
curl "http://localhost:8000/api/v1/inventory?medicine=Dollo&latitude=19.076&longitude=72.8777&radius_km=5&page_size=5" \
  -H "Authorization: Bearer $TOKEN"
```

Live event stream:

```bash
curl "http://localhost:8000/api/v1/events/stream?types=LowStockAlert,ForecastUpdated&timeout_seconds=300" \
  -H "Authorization: Bearer $TOKEN"
```

Forecast lookup:

```bash
curl "http://localhost:8000/api/v1/forecast?medicine=Dolo650&city=Mumbai" \
  -H "Authorization: Bearer $TOKEN"
```

Substitute lookup:

```bash
curl "http://localhost:8000/api/v1/substitute?medicine=Dol650&latitude=19.076&longitude=72.8777" \
  -H "Authorization: Bearer $TOKEN"
```
