# TypeScript Integration

```ts
type AuthResponse = {
  access_token: string;
  refresh_token: string;
  role: "Admin" | "Pharmacy" | "Consumer";
};

type InventoryIntelligence = {
  medicine_name: string;
  generic: string;
  stock: number;
  stock_status: string;
  forecast_risk: number;
  substitutes: string[];
  pharmacy?: {
    id: string;
    name: string;
    city: string;
  };
  distance_km?: number;
};

const baseUrl = "http://localhost:8000";

async function json<T>(path: string, token = "", init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${baseUrl}${path}`, { ...init, headers });
  if (!response.ok) throw new Error(`MediAtlas error ${response.status}`);
  return response.json() as Promise<T>;
}

async function demo() {
  const auth = await json<AuthResponse>("/api/v1/auth/login", "", {
    method: "POST",
    body: JSON.stringify({ email: "demo@mediatlas.local", password: "DemoPassword123!" })
  });

  const query = new URLSearchParams({
    latitude: "19.076",
    longitude: "72.8777",
    medicine: "Dolo650",
    page_size: "5"
  });
  const inventory = await json<{ items: InventoryIntelligence[] }>(
    `/api/v1/inventory?${query}`,
    auth.access_token
  );
  console.log(inventory.items);
}
```
