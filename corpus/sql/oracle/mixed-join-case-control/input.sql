INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT o.order_id, c.customer_key, o.order_date,
       CASE WHEN o.status = 'closed' THEN o.amount ELSE 0 END
FROM stg.orders o JOIN dw.dim_customer c ON c.customer_id = o.customer_id, etl.control ctl
WHERE ctl.table_name = 'fact_sales' AND ctl.enabled = 1;
