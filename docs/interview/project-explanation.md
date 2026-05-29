# Project Explanation

## Simple Explanation

MediAtlas is a real-time pharmacy intelligence platform. It simulates a large pharmacy network, tracks medicine inventory, predicts demand and shortages, and recommends substitutes when a medicine is unavailable.

## Intermediate Explanation

MediAtlas behaves like infrastructure that a healthcare app can call. It has FastAPI services, MongoDB for operational reads, PostgreSQL for warehouse layers, Redis Streams for events, forecasting logic, disease outbreak simulation, supplier restocking, JWT auth, webhooks, monitoring, and a React dashboard.

## Advanced Explanation

The system separates operational APIs from event-driven simulation and analytics. Inventory changes are emitted to Redis Streams, consumers persist raw events and deliver webhooks, and warehouse SQL transforms raw snapshots into clean and feature layers. Forecasting combines historical demand, seasonality, stock pressure, holiday signals, weather score, and outbreak severity.

## Integration Layer

For AI consumers like MediFast, MediAtlas exposes a single composed `/availability` endpoint that resolves a free-text medicine, then concurrently gathers nearby inventory, substitutes, and a forecast, returning a machine-readable summary (`available_nearby`, `nearest_distance_km`, `shortage_risk`, `recommend_substitutes`). Each section degrades independently so a slow forecast never blocks an inventory answer. This keeps the "what is the pharmacy world doing" logic inside MediAtlas while leaving all conversational reasoning and safety language to the calling system.


