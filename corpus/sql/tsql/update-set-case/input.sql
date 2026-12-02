UPDATE d
SET d.name=CASE WHEN c.name IS NULL OR c.name = '' THEN d.name ELSE c.name END,
    d.region = CASE c.region WHEN 'NA' THEN 'North America' WHEN 'EU' THEN 'Europe' ELSE c.region END
FROM dw.dim_customer AS d
JOIN stg.customers AS c ON c.customer_id = d.customer_id
WHERE d.is_current = 1
