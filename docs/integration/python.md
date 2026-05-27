# Python Integration

Install the MediAtlas package from this repository:

```bash
pip install -e .
```

```python
from integrations.client_sdk import MediAtlasClient

with MediAtlasClient("http://localhost:8000") as client:
    client.register("python-demo@mediatlas.local", "DemoPassword123!", role="Consumer")
    client.login("python-demo@mediatlas.local", "DemoPassword123!")

    inventory = client.get_inventory(
        medicine="Dolo650",
        latitude=19.076,
        longitude=72.8777,
        page_size=5,
    )
    forecast = client.get_forecast("Dolo650", "Mumbai")
    substitutes = client.get_substitutes("Dolo650", latitude=19.076, longitude=72.8777)
    nearby = client.get_nearby_pharmacies(19.076, 72.8777, medicine="Dolo650")

    def on_event(event: dict) -> None:
        print(event["type"], event["payload"])

    client.subscribe_events(
        callback=on_event,
        event_types=["LowStockAlert", "ForecastUpdated"],
        timeout_seconds=60,
    )
```
