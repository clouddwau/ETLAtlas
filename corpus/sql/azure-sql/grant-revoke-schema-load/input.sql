REVOKE UPDATE ON OBJECT::dw.fact_sales FROM public
INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT o.order_id, d.customer_key, o.order_date, o.amount
FROM stg.orders AS o
JOIN dw.dim_customer AS d ON d.customer_id = o.customer_id AND d.is_current = 1
GRANT SELECT ON SCHEMA::dw TO public
