INSERT INTO etl.load_log (table_name, message, logged_at)
VALUES ('dw.daily_sales', 'Rebuilt from stg.orders; joined to stg.customers \
on customer_id; grouped by day and region', SYSDATETIME())
INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
SELECT o.order_date, c.region, SUM(o.amount), COUNT(*)
FROM stg.orders AS o
JOIN stg.customers AS c ON c.customer_id = o.customer_id
GROUP BY o.order_date, c.region
