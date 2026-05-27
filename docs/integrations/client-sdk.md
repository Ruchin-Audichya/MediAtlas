# External Client Integration

MediAtlas is an infrastructure service. External products, including future AI assistants, should integrate through HTTP APIs or the generic client SDK in `backend/integrations/client_sdk`.

The SDK provides:

- `get_inventory`
- `get_nearby_pharmacies`
- `get_substitutes`
- `get_forecast`
- `get_stock_alerts`
- `search_medicine`

The SDK does not depend on any MediFast AI code and should remain independent.

Current maintained examples live in `docs/integration/python.md`, `docs/integration/typescript.md`, and `backend/integrations/client_sdk/README.md`.
