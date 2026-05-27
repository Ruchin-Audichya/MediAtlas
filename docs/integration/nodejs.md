# Node.js Integration

```js
const baseUrl = "http://localhost:8000";

async function request(path, options = {}, token = "") {
  const headers = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    ...(options.headers ?? {})
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${baseUrl}${path}`, { ...options, headers });
  if (!response.ok) throw new Error(`MediAtlas request failed: ${response.status}`);
  return response.json();
}

async function main() {
  await request("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify({
      email: "node-demo@mediatlas.local",
      password: "DemoPassword123!",
      role: "Consumer"
    })
  }).catch(() => undefined);

  const auth = await request("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({
      email: "node-demo@mediatlas.local",
      password: "DemoPassword123!"
    })
  });

  const params = new URLSearchParams({
    latitude: "19.076",
    longitude: "72.8777",
    medicine: "Dolo650",
    radius_km: "5",
    page_size: "5"
  });
  const inventory = await request(`/api/v1/inventory?${params}`, {}, auth.access_token);
  console.log(inventory.items);
}

main();
```
