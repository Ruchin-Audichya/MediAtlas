from integrations.client_sdk import MediAtlasClient


def main() -> None:
    with MediAtlasClient("http://localhost:8000") as client:
        client.register("sdk-demo@mediatlas.local", "DemoPassword123!", role="Consumer")
        client.login("sdk-demo@mediatlas.local", "DemoPassword123!")
        response = client.get_nearby_pharmacies(
            latitude=19.076,
            longitude=72.8777,
            medicine="Dolo650",
            radius_km=5,
        )
        print(response)


if __name__ == "__main__":
    main()
