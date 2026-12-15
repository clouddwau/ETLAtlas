INSERT INTO dw.region_orders (region, region_label, amount_gross)
SELECT c.region, r.region_label, amount*1.2
FROM dbo.orders o JOIN dbo.customers c ON o.customer_id = c.customer_id, dbo.regions r
WHERE r.region = c.region AND c.customer_id IN(SELECT customer_id FROM stg.customers)
