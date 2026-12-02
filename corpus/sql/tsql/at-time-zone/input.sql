INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT o.order_id, d.customer_key,
       CAST(CAST(o.order_date AS datetime2) AT TIME ZONE 'UTC' AT TIME ZONE 'Tokyo Standard Time' AS date),
       o.amount
FROM stg.orders AS o
JOIN dw.dim_customer AS d ON d.customer_id = o.customer_id AND d.is_current = 1
