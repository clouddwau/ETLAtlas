INSERT INTO dw.region_median (region, median_amount)
SELECT DISTINCT c.region,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY o.amount) OVER (PARTITION BY c.region)
FROM dbo.orders AS o
JOIN dbo.customers AS c ON c.customer_id = o.customer_id
