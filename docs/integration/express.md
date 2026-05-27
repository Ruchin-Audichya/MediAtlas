# Express Integration

```js
import express from "express";

const app = express();
const baseUrl = "http://localhost:8000";

async function mediatlas(path, token) {
  const response = await fetch(`${baseUrl}${path}`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" }
  });
  if (!response.ok) throw new Error(`MediAtlas failed: ${response.status}`);
  return response.json();
}

app.get("/availability", async (req, res, next) => {
  try {
    const token = process.env.MEDIATLAS_TOKEN;
    const medicine = String(req.query.medicine ?? "Dolo650");
    const query = new URLSearchParams({
      latitude: String(req.query.lat ?? "19.076"),
      longitude: String(req.query.lon ?? "72.8777"),
      medicine,
      page_size: "5"
    });
    res.json(await mediatlas(`/api/v1/inventory?${query}`, token));
  } catch (error) {
    next(error);
  }
});

app.listen(3000);
```
