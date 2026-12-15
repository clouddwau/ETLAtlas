WITH big AS (
    SELECT order_id, customer_id, amount FROM dbo.orders WHERE amount >= 1000
)
SELECT order_id, customer_id, amount
INTO #priority_orders
FROM big
UNION ALL
SELECT order_id, customer_id, amount
FROM stg.orders
WHERE status = 'closed'
GO
INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT p.order_id, p.customer_id, CAST(GETDATE() AS date), p.amount
FROM #priority_orders AS p
