TRUNCATE TABLE stg.orders
INSERT INTO stg.orders (order_id, customer_id, order_date, amount, status)
SELECT order_id, customer_id, order_date, amount, status
FROM dbo.orders
WHERE status <> 'void'
