INSERT INTO clean.inventory_daily (
    snapshot_date,
    pharmacy_id,
    medicine_id,
    medicine_name,
    stock,
    price,
    demand_score,
    availability_status,
    city,
    updated_at
)
SELECT
    CURRENT_DATE AS snapshot_date,
    inventory.pharmacy_id,
    inventory.medicine_id,
    INITCAP(TRIM(inventory.medicine_name)) AS medicine_name,
    GREATEST(inventory.stock, 0) AS stock,
    inventory.price,
    LEAST(GREATEST(inventory.demand_score, 0), 1) AS demand_score,
    inventory.availability_status,
    pharmacy.city,
    NOW()
FROM raw.inventory_snapshot inventory
JOIN raw.pharmacy_snapshot pharmacy
    ON pharmacy.pharmacy_id = inventory.pharmacy_id
WHERE inventory.expiry > CURRENT_DATE + INTERVAL '30 days'
ON CONFLICT (snapshot_date, pharmacy_id, medicine_id)
DO UPDATE SET
    stock = EXCLUDED.stock,
    price = EXCLUDED.price,
    demand_score = EXCLUDED.demand_score,
    availability_status = EXCLUDED.availability_status,
    city = EXCLUDED.city,
    updated_at = NOW();

