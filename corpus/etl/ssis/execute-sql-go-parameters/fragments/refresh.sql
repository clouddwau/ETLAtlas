DELETE FROM stg.orders WHERE order_date >= '2024-01-01'
GO
INSERT INTO stg.orders (order_id, customer_id, order_date, amount, status)
SELECT order_id, customer_id, order_date, amount, status FROM dbo.orders WHERE order_date >= '2024-01-01'
