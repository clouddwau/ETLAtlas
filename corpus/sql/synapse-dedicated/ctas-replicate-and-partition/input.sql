CREATE TABLE dw.dim_customer_copy
WITH (DISTRIBUTION = REPLICATE, CLUSTERED INDEX (customer_id))
AS
SELECT customer_id, name, region FROM dbo.customers WHERE region IS NOT NULL;

CREATE TABLE dw.fact_sales_p
WITH (DISTRIBUTION = HASH(customer_key), CLUSTERED COLUMNSTORE INDEX,
      PARTITION (order_date RANGE RIGHT FOR VALUES ('2024-01-01', '2025-01-01')))
AS
SELECT f.order_id, f.customer_key, f.order_date, f.amount
FROM dw.fact_sales AS f
JOIN dw.dim_customer AS d ON d.customer_key = f.customer_key
WHERE d.is_current = 1;
