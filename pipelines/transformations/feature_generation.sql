INSERT INTO feature.demand_forecast_features (
    feature_date,
    medicine_id,
    medicine_name,
    city,
    season,
    stock_level,
    historical_demand,
    nearby_demand,
    weather_score,
    pharmacy_category,
    holiday_flag,
    target_demand
)
SELECT
    inventory.snapshot_date AS feature_date,
    inventory.medicine_id,
    inventory.medicine_name,
    inventory.city,
    CASE
        WHEN EXTRACT(MONTH FROM inventory.snapshot_date) IN (12, 1, 2) THEN 'winter'
        WHEN EXTRACT(MONTH FROM inventory.snapshot_date) IN (3, 4, 5) THEN 'summer'
        WHEN EXTRACT(MONTH FROM inventory.snapshot_date) IN (6, 7, 8, 9) THEN 'monsoon'
        ELSE 'festival'
    END AS season,
    AVG(inventory.stock)::NUMERIC(12, 2) AS stock_level,
    AVG(inventory.demand_score)::NUMERIC(12, 4) AS historical_demand,
    (AVG(inventory.demand_score) * COUNT(DISTINCT inventory.pharmacy_id))::NUMERIC(12, 4)
        AS nearby_demand,
    CASE
        WHEN inventory.city IN ('Mumbai', 'Chennai', 'Kolkata', 'Kochi') THEN 0.72
        WHEN inventory.city IN ('Delhi', 'Jaipur', 'Lucknow') THEN 0.64
        ELSE 0.50
    END AS weather_score,
    COALESCE(pharmacy.pharmacy_type, 'retail') AS pharmacy_category,
    (
        EXTRACT(MONTH FROM inventory.snapshot_date) IN (10, 11)
        OR TO_CHAR(inventory.snapshot_date, 'MM-DD') IN ('01-26', '08-15', '10-02', '12-25')
    ) AS holiday_flag,
    (AVG(inventory.demand_score) * 100 + GREATEST(0, 80 - AVG(inventory.stock)))::NUMERIC(12, 4)
        AS target_demand
FROM clean.inventory_daily inventory
LEFT JOIN clean.pharmacy pharmacy
    ON pharmacy.pharmacy_id = inventory.pharmacy_id
GROUP BY
    inventory.snapshot_date,
    inventory.medicine_id,
    inventory.medicine_name,
    inventory.city,
    pharmacy.pharmacy_type
ON CONFLICT (feature_date, medicine_id, city, pharmacy_category)
DO UPDATE SET
    stock_level = EXCLUDED.stock_level,
    historical_demand = EXCLUDED.historical_demand,
    nearby_demand = EXCLUDED.nearby_demand,
    weather_score = EXCLUDED.weather_score,
    holiday_flag = EXCLUDED.holiday_flag,
    target_demand = EXCLUDED.target_demand,
    created_at = NOW();

