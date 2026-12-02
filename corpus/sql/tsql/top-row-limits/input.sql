DELETE TOP (5000) FROM stg.orders
WHERE status = 'void'
INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT TOP (10) WITH TIES o.order_id, o.customer_id, o.order_date, o.amount
FROM stg.orders AS o
ORDER BY o.amount DESC
SELECT o.order_id, o.amount
FROM stg.orders AS o
ORDER BY o.order_date DESC
OFFSET 10 ROWS FETCH NEXT 10 ROWS ONLY
