CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS clean;
CREATE SCHEMA IF NOT EXISTS feature;

CREATE TABLE IF NOT EXISTS raw.inventory_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    aggregate_id TEXT NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    producer TEXT NOT NULL,
    payload JSONB NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS raw.pharmacy_snapshot (
    pharmacy_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    rating NUMERIC(2, 1) NOT NULL,
    delivery_available BOOLEAN NOT NULL,
    open_time TIME NOT NULL,
    close_time TIME NOT NULL,
    contact TEXT NOT NULL,
    pharmacy_type TEXT NOT NULL,
    delivery_radius NUMERIC(5, 2) NOT NULL,
    extracted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS raw.inventory_snapshot (
    inventory_key TEXT PRIMARY KEY,
    medicine_id TEXT NOT NULL,
    medicine_name TEXT NOT NULL,
    pharmacy_id TEXT NOT NULL,
    stock INTEGER NOT NULL,
    price NUMERIC(10, 2) NOT NULL,
    expiry DATE NOT NULL,
    demand_score NUMERIC(6, 4) NOT NULL,
    batch_number TEXT NOT NULL,
    manufacturer TEXT NOT NULL,
    availability_status TEXT NOT NULL,
    extracted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS clean.pharmacy (
    pharmacy_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    rating NUMERIC(2, 1) NOT NULL CHECK (rating BETWEEN 1 AND 5),
    delivery_available BOOLEAN NOT NULL,
    open_time TIME NOT NULL,
    close_time TIME NOT NULL,
    pharmacy_type TEXT NOT NULL,
    delivery_radius NUMERIC(5, 2) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS clean.inventory_daily (
    snapshot_date DATE NOT NULL,
    pharmacy_id TEXT NOT NULL,
    medicine_id TEXT NOT NULL,
    medicine_name TEXT NOT NULL,
    stock INTEGER NOT NULL CHECK (stock >= 0),
    price NUMERIC(10, 2) NOT NULL CHECK (price > 0),
    demand_score NUMERIC(6, 4) NOT NULL,
    availability_status TEXT NOT NULL,
    city TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (snapshot_date, pharmacy_id, medicine_id)
);

CREATE TABLE IF NOT EXISTS feature.demand_forecast_features (
    feature_date DATE NOT NULL,
    medicine_id TEXT NOT NULL,
    medicine_name TEXT NOT NULL,
    city TEXT NOT NULL,
    season TEXT NOT NULL,
    stock_level NUMERIC(12, 2) NOT NULL,
    historical_demand NUMERIC(12, 4) NOT NULL,
    nearby_demand NUMERIC(12, 4) NOT NULL,
    weather_score NUMERIC(6, 4) NOT NULL,
    pharmacy_category TEXT NOT NULL,
    holiday_flag BOOLEAN NOT NULL,
    target_demand NUMERIC(12, 4),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (feature_date, medicine_id, city, pharmacy_category)
);

CREATE INDEX IF NOT EXISTS idx_clean_inventory_city_medicine
    ON clean.inventory_daily (city, medicine_name, snapshot_date);

CREATE INDEX IF NOT EXISTS idx_feature_demand_lookup
    ON feature.demand_forecast_features (medicine_name, city, feature_date);

