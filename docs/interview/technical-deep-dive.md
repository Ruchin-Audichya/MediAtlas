# Technical Deep Dive

## Why Redis Streams?

Redis Streams provide durable append-only event streams, consumer groups, retries, and dead-letter handling without introducing Kafka operational overhead for a resume-scale project.

## Why MongoDB?

MongoDB fits operational pharmacy and inventory documents, geospatial indexes, flexible simulator fields, webhook deliveries, outbreak records, and high-read API patterns.

## Why PostgreSQL?

PostgreSQL is used for warehouse-style raw, clean, and feature layers where SQL transformations, constraints, and analytical queries are stronger.

## Why FastAPI?

FastAPI gives type-driven API development, automatic OpenAPI docs, high throughput, Pydantic validation, and clean async support for MongoDB, Redis, and HTTP clients.

## Why Event Streams?

Inventory updates, disease outbreaks, restocks, low-stock alerts, and forecast updates are naturally asynchronous. Event streams decouple simulation from consumers, webhooks, and warehouse ingestion.

## Tradeoffs

- Redis Streams are simpler than Kafka but less suited for very large multi-region event retention.
- MongoDB supports flexible documents but requires careful schema discipline.
- Synthetic data enables demos without real pharmacy APIs, but production integration would need contracts with pharmacies and suppliers.
- Forecasting is practical and explainable, but a production system would train on real purchase and fulfillment history.

