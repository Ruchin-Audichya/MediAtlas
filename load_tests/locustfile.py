from random import choice, uniform

from locust import HttpUser, between, task


MEDICINES = ["Dolo650", "Paracetamol", "Crocin", "Vitamin C", "ORS", "Benadryl"]
CITIES = {
    "Mumbai": (19.076, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Bengaluru": (12.9716, 77.5946),
    "Jaipur": (26.9124, 75.7873),
}


class MediAtlasUser(HttpUser):
    wait_time = between(0.2, 1.5)

    def on_start(self) -> None:
        self.token = self._login_or_register()
        self.headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @task(5)
    def nearby_inventory_search(self) -> None:
        city, (lat, lon) = choice(list(CITIES.items()))
        medicine = choice(MEDICINES)
        self.client.get(
            "/api/v1/pharmacies/nearby",
            params={
                "latitude": lat + uniform(-0.03, 0.03),
                "longitude": lon + uniform(-0.03, 0.03),
                "radius_km": 5,
                "medicine": medicine,
            },
            headers=self.headers,
            name="/pharmacies/nearby",
        )

    @task(3)
    def inventory_lookup(self) -> None:
        self.client.get(
            "/api/v1/inventory",
            params={"medicine": choice(MEDICINES), "page_size": 25},
            headers=self.headers,
            name="/inventory",
        )

    @task(2)
    def forecast_lookup(self) -> None:
        self.client.get(
            "/api/v1/forecast",
            params={"medicine": choice(MEDICINES), "city": choice(list(CITIES.keys()))},
            headers=self.headers,
            name="/forecast",
        )

    @task(2)
    def substitute_lookup(self) -> None:
        self.client.get(
            "/api/v1/substitute",
            params={"medicine": choice(MEDICINES)},
            headers=self.headers,
            name="/substitute",
        )

    def _login_or_register(self) -> str | None:
        email = f"load-{id(self)}@mediatlas.local"
        password = "LoadTest123!"
        self.client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "role": "Consumer"},
            name="/auth/register",
        )
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
            name="/auth/login",
        )
        if response.status_code != 200:
            return None
        return response.json()["access_token"]

