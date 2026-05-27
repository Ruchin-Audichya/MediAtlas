# System Design Explanation

## Core Components

- Gateway service exposes external APIs.
- Pharmacy service manages pharmacy profiles and geospatial lookup.
- Inventory service owns stock state and simulation.
- Forecast service estimates future demand and shortage risk.
- Substitute service ranks replacement medicines.
- Event consumer persists stream events and delivers webhooks.
- Frontend provides an operations console.

## Scalability

- API services scale horizontally behind a load balancer.
- MongoDB geospatial and inventory indexes support low-latency lookup.
- Redis Streams consumer groups scale event processing.
- PostgreSQL warehouse tables separate analytics from operational traffic.
- Cache TTLs reduce hot-path pressure on MongoDB and forecast computation.

## Failure Handling

- SDK has retries, exponential backoff, fallbacks, and a circuit breaker.
- Redis stream consumers retry failed messages and move exhausted messages to DLQ.
- Webhook deliveries retry with backoff and persist failure state.
- Readiness endpoints expose dependency health.

