DELETE FROM stg.orders
OUTPUT DELETED.order_id, DELETED.customer_id, DELETED.order_date, DELETED.amount
INTO dw.fact_sales (order_id, customer_key, order_date, amount)
WHERE status = 'closed';
