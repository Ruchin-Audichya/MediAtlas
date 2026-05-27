# Demo Flows

Run:

```powershell
python scripts/demo_flows.py --scenario all
```

## Scenario 1: User Searches "I need Dolo650"

Flow:

- Resolve free text with `/medicine/resolve`.
- Query `/inventory`.
- Query `/forecast`.
- Query `/substitute`.
- Query `/pharmacies/nearby`.

## Scenario 2: Flu Outbreak

Flow:

- Create a Jaipur flu outbreak event.
- Publish `DiseaseOutbreak` to Redis Streams.
- Inventory simulation increases demand for fever, cough, and Vitamin C medicines.
- Forecasts factor active outbreak severity into demand and shortage risk.
- Event consumer queues webhook notifications for registered listeners.

## Scenario 3: Low Stock Alert and Recovery

Flow:

- Force one Dolo650 inventory record into low-stock state.
- Insert a stock alert.
- Publish `LowStockAlert`.
- Apply restock recovery.
- Publish `RestockCompleted`.

## Scenario 4: Future MediFast Integration

Flow:

- External AI system performs its own medical reasoning.
- External AI calls MediAtlas medicine search, inventory, substitute, and forecast APIs.
- MediAtlas returns infrastructure intelligence only.
- External AI generates the final conversational response.

