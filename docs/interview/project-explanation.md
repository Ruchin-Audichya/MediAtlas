# Project Explanation

## Simple Explanation

MediAtlas is a real-time pharmacy intelligence platform. It simulates a large pharmacy network, tracks medicine inventory, predicts demand and shortages, and recommends substitutes when a medicine is unavailable.

## Intermediate Explanation

MediAtlas behaves like infrastructure that a healthcare app can call. It has FastAPI services, MongoDB for operational reads, PostgreSQL for warehouse layers, Redis Streams for events, forecasting logic, disease outbreak simulation, supplier restocking, JWT auth, webhooks, monitoring, and a React dashboard.

## Advanced Explanation

The system separates operational APIs from event-driven simulation and analytics. Inventory changes are emitted to Redis Streams, consumers persist raw events and deliver webhooks, and warehouse SQL transforms raw snapshots into clean and feature layers. Forecasting combines historical demand, seasonality, stock pressure, holiday signals, weather score, and outbreak severity.

