CREATE TABLE dw.fact_sales_new
WITH (DISTRIBUTION = HASH(customer_key), CLUSTERED COLUMNSTORE INDEX)
AS
SELECT o.order_id, d.customer_key, o.order_date, o.amount
FROM stg.orders AS o
JOIN dw.dim_customer AS d ON d.customer_id = o.customer_id AND d.is_current = 1
RENAME OBJECT dw.fact_sales TO fact_sales_old
RENAME OBJECT dw.fact_sales_new TO fact_sales
