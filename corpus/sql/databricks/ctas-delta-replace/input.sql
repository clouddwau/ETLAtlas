CREATE OR REPLACE TABLE dw.daily_sales
USING DELTA
PARTITIONED BY (order_date)
AS SELECT o.order_date, c.region, SUM(o.amount) AS total_amount, COUNT(*) AS order_count
FROM stg.orders AS o
JOIN stg.customers AS c ON c.customer_id = o.customer_id
GROUP BY o.order_date, c.region;
