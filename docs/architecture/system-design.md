# MediAtlas System Design

## Product Surface

MediAtlas answers pharmacy availability questions by combining geospatial pharmacy search, synthetic live inventory, demand forecasting, shortage risk, and substitute recommendations. It is an infrastructure service and is intentionally decoupled from external AI products.

## Services

- `gateway-service`: public API facade for users and external integration flows.
- `pharmacy-service`: pharmacy profile reads and 10,000-pharmacy seed generation.
- `inventory-service`: 100,000+ inventory seed generation, APIs, and 30-second stock simulation.
- `forecast-service`: demand forecast API backed by feature and model code.
- `substitute-service`: medicine graph and substitute recommendation scoring.
- `event-consumer`: Redis Streams consumer that lands event data into raw storage.

## Data Stores

- MongoDB: operational pharmacy, inventory, alert, and raw event reads.
- PostgreSQL: raw, clean, and feature warehouse tables.
- Redis Streams: real-time inventory and demand event bus.
- ChromaDB: semantic medicine index for future alias and interaction search.

## Event Flow

1. Inventory simulation samples active inventory records every 30 seconds.
2. Stock changes, restocks, demand spikes, and low-stock alerts are published to Redis Streams.
3. Consumer groups process events with retries.
4. Failed events move to a dead-letter stream after repeated failure.
5. Raw event data is available for warehouse ingestion and monitoring.

## Query Flow

1. User asks for a medicine near a location.
2. Gateway performs Mongo geospatial search.
3. Gateway joins matching pharmacy IDs to inventory records.
4. Forecast engine estimates near-term demand and shortage risk.
5. Substitute engine scores equivalent medicines using availability, price, distance, and side-effect similarity.
