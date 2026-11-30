CREATE TABLE dw.fact_sales
WITH (DISTRIBUTION = HASH(customer_key))
AS
SELECT o.order_id, d.customer_key, o.order_date, o.amount
FROM stg.orders AS o
JOIN dw.dim_customer AS d ON d.customer_id = o.customer_id
