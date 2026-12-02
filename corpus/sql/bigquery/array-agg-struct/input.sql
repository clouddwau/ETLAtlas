CREATE OR REPLACE TABLE dw.customer_recent_orders AS
SELECT c.customer_id,
       ANY_VALUE(c.region) AS region,
       ARRAY_AGG(STRUCT(o.order_id, o.order_date, o.amount) ORDER BY o.order_date DESC LIMIT 5) AS recent_orders,
       SAFE_CAST(COUNT(o.order_id) AS INT64) AS order_count
FROM stg.customers AS c
LEFT JOIN stg.orders AS o ON o.customer_id = c.customer_id
GROUP BY c.customer_id;
