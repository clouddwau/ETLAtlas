INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT order_id, customer_id, order_date, amount
FROM raw.orders
WHERE status = 'shipped'
INTERSECT
SELECT order_id, customer_id, order_date, amount
FROM stg.orders;
(SELECT customer_id, region FROM stg.customers)
UNION
(SELECT customer_id, region FROM dw.dim_customer WHERE is_current = 1);
