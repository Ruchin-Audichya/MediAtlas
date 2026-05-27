# FastAPI Integration

```python
from fastapi import FastAPI
from integrations.client_sdk import MediAtlasClient

app = FastAPI()


@app.get("/availability")
def availability(medicine: str, lat: float, lon: float):
    with MediAtlasClient("http://localhost:8000") as client:
        client.login("service@mediatlas.local", "ServicePassword123!")
        return {
            "inventory": client.get_inventory(medicine=medicine, latitude=lat, longitude=lon),
            "substitutes": client.get_substitutes(medicine, lat, lon),
            "forecast": client.get_forecast(medicine, "Mumbai"),
        }
```
